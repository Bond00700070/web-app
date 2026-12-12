"""booktrans CLI."""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path
from typing import Optional

from .jobs import JobStatus, JobStore
from .pipeline import PipelineConfig, create_job, run_job
from .settings import Settings
from .translators import make_translator


def main(argv: Optional[list[str]] = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )
    p = _build_parser()
    args = p.parse_args(argv)
    settings = Settings()
    settings.ensure()
    store = JobStore(settings.db_path)
    try:
        if args.cmd == "translate":
            return _cmd_translate(args, settings, store)
        if args.cmd == "list":
            return _cmd_list(args, store)
        if args.cmd == "resume":
            return _cmd_resume(args, settings, store)
        if args.cmd == "cancel":
            return _cmd_cancel(args, store)
        if args.cmd == "serve":
            return _cmd_serve(args, settings)
    finally:
        store.close()
    p.print_help()
    return 2


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="booktrans")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("translate", help="translate a single file end-to-end")
    s.add_argument("file", type=Path)
    s.add_argument("--to", dest="target_lang", required=True)
    s.add_argument("--from", dest="source_lang")
    s.add_argument("--provider", required=True,
                   choices=("openai", "gemini", "mistral", "ollama"))
    s.add_argument("--model", required=True)
    s.add_argument("--out", type=Path)
    s.add_argument("--batch-size", type=int, default=8)

    s = sub.add_parser("list", help="list jobs")
    s.add_argument("--limit", type=int, default=50)

    s = sub.add_parser("resume", help="resume a job by id")
    s.add_argument("job_id", type=int)

    s = sub.add_parser("cancel", help="cancel a job")
    s.add_argument("job_id", type=int)

    s = sub.add_parser("serve", help="start the web UI + API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)

    return p


def _build_translator(provider: str, model: str, settings: Settings):
    kwargs = {"model": model}
    if provider == "openai":
        kwargs["api_key"] = settings.openai_api_key
        kwargs["base_url"] = settings.openai_base_url
    elif provider == "gemini":
        kwargs["api_key"] = settings.gemini_api_key
    elif provider == "mistral":
        kwargs["api_key"] = settings.mistral_api_key
    elif provider == "ollama":
        kwargs["base_url"] = settings.ollama_base_url
    elif provider == "xai":
        kwargs["api_key"] = settings.xai_api_key
        kwargs["base_url"] = settings.xai_base_url
    return make_translator(provider, **kwargs)


def _cmd_translate(args, settings: Settings, store: JobStore) -> int:
    src = args.file.expanduser().resolve()
    if not src.exists():
        print(f"no such file: {src}", file=sys.stderr)
        return 1
    out = args.out or (settings.outputs_dir
                        / f"{src.stem}.{args.target_lang}{src.suffix}")
    job = create_job(store, source_path=src, output_path=out,
                     target_lang=args.target_lang,
                     source_lang=args.source_lang,
                     provider=args.provider, model=args.model)
    print(f"job {job.id}: {job.total_segments} segments")
    translator = _build_translator(args.provider, args.model, settings)

    def progress(j):
        pct = (100 * j.done_segments / j.total_segments) if j.total_segments else 0
        print(f"  {j.done_segments}/{j.total_segments} ({pct:.1f}%)",
              flush=True)

    final = run_job(store, job.id, translator=translator,
                    config=PipelineConfig(batch_size=args.batch_size,
                                           on_progress=progress))
    print(f"status: {final.status.value}")
    print(f"output: {final.output_path}")
    return 0 if final.status is JobStatus.DONE else 1


def _cmd_list(args, store: JobStore) -> int:
    for j in store.list_jobs(limit=args.limit):
        pct = (100 * j.done_segments / j.total_segments) if j.total_segments else 0
        print(f"{j.id:5d} {j.status.value:9s} {j.provider}/{j.model:24s} "
              f"→ {j.target_lang:6s} {j.done_segments}/{j.total_segments} "
              f"({pct:.1f}%)  {j.source_path}")
    return 0


def _cmd_resume(args, settings: Settings, store: JobStore) -> int:
    try:
        job = store.get_job(args.job_id)
    except KeyError:
        print(f"no such job {args.job_id}", file=sys.stderr)
        return 1
    translator = _build_translator(job.provider, job.model, settings)
    final = run_job(store, job.id, translator=translator)
    print(f"status: {final.status.value}")
    return 0 if final.status is JobStatus.DONE else 1


def _cmd_cancel(args, store: JobStore) -> int:
    try:
        store.set_job_status(args.job_id, JobStatus.CANCELLED)
    except KeyError:
        print(f"no such job {args.job_id}", file=sys.stderr)
        return 1
    return 0


def _cmd_serve(args, settings: Settings) -> int:
    import uvicorn
    from .api import create_app
    app = create_app(settings)
    uvicorn.run(app, host=args.host, port=args.port,
                log_level="info", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())

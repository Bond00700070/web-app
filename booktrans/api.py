"""FastAPI app for booktrans."""
from __future__ import annotations

import shutil
import threading
from pathlib import Path
from typing import Optional

from fastapi import (BackgroundTasks, Depends, FastAPI, File, Form,
                     HTTPException, UploadFile)
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from .jobs import Job, JobStatus, JobStore
from .pipeline import PipelineConfig, create_job, run_job
from .settings import Settings
from .translators import Translator, make_translator


def create_app(settings: Optional[Settings] = None,
               *, store: Optional[JobStore] = None,
               translator_factory=None) -> FastAPI:
    """Build a FastAPI app.

    `translator_factory(provider, model)` overrides the default
    `make_translator` wiring (for tests).
    """
    s = settings or Settings()
    s.ensure()
    job_store = store or JobStore(s.db_path)

    app = FastAPI(title="booktrans", version="0.1.0")
    app.state.settings = s
    app.state.store = job_store
    app.state.translator_factory = (translator_factory
                                     or _default_translator_factory(s))
    # We track running threads so cancel() can be observed.
    app.state.threads = {}

    web_dir = Path(__file__).parent / "web"
    if (web_dir / "static").exists():
        app.mount("/static",
                  StaticFiles(directory=str(web_dir / "static")),
                  name="static")
    templates = Jinja2Templates(directory=str(web_dir / "templates"))

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return templates.TemplateResponse(
            request=request, name="index.html", context={})

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/providers")
    def providers():
        return {
            "providers": [
                {"name": "openai",
                 "available": bool(s.openai_api_key) or bool(s.openai_base_url),
                 "default_model": "gpt-4o-mini"},
                {"name": "gemini",
                 "available": bool(s.gemini_api_key),
                 "default_model": "gemini-1.5-flash"},
                {"name": "mistral",
                 "available": bool(s.mistral_api_key),
                 "default_model": "mistral-large-latest"},
                {"name": "ollama",
                 "available": True,
                 "default_model": "llama3.1:8b"},
                {"name": "xai",
                 "available": bool(s.xai_api_key) or bool(s.xai_base_url),
                 "default_model": "grok-4.7"},
            ],
        }

    @app.post("/api/jobs", status_code=201)
    async def upload(background_tasks: BackgroundTasks,
                     file: UploadFile = File(...),
                     target_lang: str = Form(...),
                     provider: str = Form(...),
                     model: str = Form(...),
                     source_lang: Optional[str] = Form(None),
                     start: bool = Form(True)):
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in (".epub", ".docx", ".srt"):
            raise HTTPException(415, f"unsupported file type: {suffix}")
        # Persist upload to disk so we can resume later.
        upload_path = s.uploads_dir / file.filename
        # avoid clobbering — append a counter if needed
        upload_path = _unique_path(upload_path)
        with upload_path.open("wb") as fh:
            shutil.copyfileobj(file.file, fh)
        out_path = (s.outputs_dir
                    / f"{upload_path.stem}.{target_lang}{upload_path.suffix}")
        out_path = _unique_path(out_path)

        try:
            job = create_job(job_store, source_path=upload_path,
                             output_path=out_path,
                             target_lang=target_lang, source_lang=source_lang,
                             provider=provider, model=model)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(400, str(exc))
        if start:
            _spawn_run(app, job.id)
        return _job_view(job_store.get_job(job.id))

    @app.get("/api/jobs")
    def list_jobs():
        return [_job_view(j) for j in job_store.list_jobs()]

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: int):
        try:
            return _job_view(job_store.get_job(job_id))
        except KeyError:
            raise HTTPException(404, "no such job")

    @app.post("/api/jobs/{job_id}/run")
    def run(job_id: int):
        try:
            job = job_store.get_job(job_id)
        except KeyError:
            raise HTTPException(404, "no such job")
        if job.status is JobStatus.RUNNING:
            return _job_view(job)
        _spawn_run(app, job_id)
        return _job_view(job_store.get_job(job_id))

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(job_id: int):
        try:
            job = job_store.get_job(job_id)
        except KeyError:
            raise HTTPException(404, "no such job")
        if job.status in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED):
            return _job_view(job)
        job_store.set_job_status(job_id, JobStatus.CANCELLED)
        return _job_view(job_store.get_job(job_id))

    @app.get("/api/jobs/{job_id}/download")
    def download(job_id: int):
        try:
            job = job_store.get_job(job_id)
        except KeyError:
            raise HTTPException(404, "no such job")
        out = Path(job.output_path)
        if not out.exists():
            raise HTTPException(409, "output not ready yet")
        return FileResponse(out, filename=out.name)

    return app


def _job_view(j: Job) -> dict:
    pct = (100 * j.done_segments / j.total_segments) if j.total_segments else 0
    return {
        "id": j.id,
        "source_path": j.source_path,
        "output_path": j.output_path,
        "target_lang": j.target_lang,
        "source_lang": j.source_lang,
        "provider": j.provider,
        "model": j.model,
        "status": j.status.value,
        "total_segments": j.total_segments,
        "done_segments": j.done_segments,
        "percent": round(pct, 1),
        "error": j.error,
        "created_at": j.created_at,
        "started_at": j.started_at,
        "finished_at": j.finished_at,
    }


def _unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    stem, suffix = p.stem, p.suffix
    i = 2
    while True:
        cand = p.with_name(f"{stem}-{i}{suffix}")
        if not cand.exists():
            return cand
        i += 1


def _default_translator_factory(s: Settings):
    def make(provider: str, model: str) -> Translator:
        kwargs = {"model": model}
        if provider == "openai":
            kwargs["api_key"] = s.openai_api_key
            kwargs["base_url"] = s.openai_base_url
        elif provider == "gemini":
            kwargs["api_key"] = s.gemini_api_key
        elif provider == "mistral":
            kwargs["api_key"] = s.mistral_api_key
        elif provider == "ollama":
            kwargs["base_url"] = s.ollama_base_url
        elif provider == "xai":
            kwargs["api_key"] = s.xai_api_key
            kwargs["base_url"] = s.xai_base_url
        return make_translator(provider, **kwargs)
    return make


def _spawn_run(app: FastAPI, job_id: int) -> None:
    store: JobStore = app.state.store
    factory = app.state.translator_factory
    job = store.get_job(job_id)
    translator = factory(job.provider, job.model)

    def runner():
        run_job(store, job_id, translator=translator,
                config=PipelineConfig(batch_size=8))

    t = threading.Thread(target=runner, daemon=True,
                          name=f"booktrans-job-{job_id}")
    app.state.threads[job_id] = t
    t.start()

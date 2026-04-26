"""Translation pipeline — orchestrates segmenter + translator + format
handler against the SQLite job store.

Crash-safe contract:
  - All translated segments are persisted to SQLite immediately as they
    arrive, before any output file is written.
  - On resume, in-flight segments revert to pending and are retried.
  - The output file is materialised at the end *and* anytime a caller
    asks via `materialise_output()` — partial outputs preserve source
    text for un-translated leaves.
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .formats import open_document
from .jobs import Job, JobStatus, JobStore, SegmentRow, SegmentStatus
from .segment import Segment, segment_text
from .translators import Translator


log = logging.getLogger(__name__)


@dataclass
class PipelineConfig:
    batch_size: int = 8
    max_chars: int = 600
    max_retries_per_segment: int = 3
    on_progress: Optional[Callable[[Job], None]] = None


def create_job(store: JobStore, *, source_path: Path,
               output_path: Path,
               target_lang: str, provider: str, model: str,
               source_lang: Optional[str] = None,
               max_chars: int = 600) -> Job:
    """Index a document and create a job + segment rows in the store."""
    doc = open_document(Path(source_path))
    job = store.create_job(
        source_path=str(source_path),
        output_path=str(output_path),
        target_lang=target_lang,
        source_lang=source_lang,
        provider=provider,
        model=model,
    )
    triples: list[tuple[str, int, str]] = []
    for leaf in doc.leaves():
        segs = segment_text(leaf.text, node_path=leaf.id, max_chars=max_chars)
        for s in segs:
            triples.append((leaf.id, s.index, s.text))
    store.add_segments(job.id, triples)
    return store.get_job(job.id)


def run_job(store: JobStore, job_id: int, *,
            translator: Translator,
            config: Optional[PipelineConfig] = None) -> Job:
    """Synchronously translate every pending segment of a job, then
    materialise the output file."""
    cfg = config or PipelineConfig()
    job = store.get_job(job_id)
    if job.status in (JobStatus.DONE, JobStatus.CANCELLED):
        return job
    store.reset_in_flight(job.id)
    store.set_job_status(job.id, JobStatus.RUNNING)

    while True:
        if store.get_job(job.id).status is JobStatus.CANCELLED:
            return store.get_job(job.id)
        batch = store.claim_pending(job.id, batch=cfg.batch_size)
        if not batch:
            break
        try:
            translated = translator.translate(
                [r.source_text for r in batch],
                target_lang=job.target_lang,
                source_lang=job.source_lang,
            )
            if len(translated) != len(batch):
                raise ValueError(
                    f"translator returned {len(translated)} for "
                    f"batch of {len(batch)}"
                )
            store.mark_segments_done(
                job.id,
                [(r.leaf_id, r.seg_index, t)
                 for r, t in zip(batch, translated)],
            )
        except Exception as exc:  # noqa: BLE001
            log.exception("batch translation failed for job %s", job.id)
            keys = [(r.leaf_id, r.seg_index) for r in batch]
            # Retry budget per segment: bump retries; segments stay
            # FAILED until the budget is exhausted, then we give up.
            store.mark_segments_failed(job.id, keys)
            # Re-flip the still-eligible ones back to pending.
            still_pending: list[tuple[str, int]] = []
            for r in batch:
                # Read fresh row to see updated retries.
                fresh = next(
                    (s for s in store.list_segments(job.id)
                     if s.leaf_id == r.leaf_id and s.seg_index == r.seg_index),
                    None,
                )
                if fresh and fresh.retries < cfg.max_retries_per_segment:
                    still_pending.append((fresh.leaf_id, fresh.seg_index))
            if still_pending:
                # Move them back to pending so we'll re-claim them.
                _set_status(store, job.id, still_pending,
                            SegmentStatus.PENDING)
                # Avoid hot-loop on persistent provider failures.
                time.sleep(0.5)
            else:
                # All segments in this batch exhausted retries → give up.
                store.set_job_status(job.id, JobStatus.FAILED,
                                     error=str(exc))
                return store.get_job(job.id)

        if cfg.on_progress is not None:
            cfg.on_progress(store.get_job(job.id))

    return materialise_output(store, job.id)


def materialise_output(store: JobStore, job_id: int) -> Job:
    """Write the output document with whatever translations we have so
    far. Leaves without a translation keep their source text."""
    job = store.get_job(job_id)
    doc = open_document(Path(job.source_path))
    rows = store.list_segments(job.id)

    # Group translated segments back by leaf_id.
    grouped: dict[str, list[SegmentRow]] = defaultdict(list)
    for r in rows:
        grouped[r.leaf_id].append(r)

    replacements: dict[str, str] = {}
    for leaf_id, segs in grouped.items():
        segs.sort(key=lambda s: s.seg_index)
        # Only emit a translation if every segment for this leaf is done;
        # otherwise leave the source text in place.
        if any(s.status is not SegmentStatus.DONE for s in segs):
            continue
        replacements[leaf_id] = " ".join(s.translated_text or "" for s in segs)

    out_path = Path(job.output_path)
    doc.write(out_path, replacements)

    # Mark done if every segment landed; otherwise leave status as-is so
    # caller can decide.
    fresh = store.get_job(job.id)
    if fresh.total_segments and fresh.done_segments == fresh.total_segments:
        return store.set_job_status(job.id, JobStatus.DONE)
    return fresh


def _set_status(store: JobStore, job_id: int,
                keys: list[tuple[str, int]],
                status: SegmentStatus) -> None:
    with store._conn:  # noqa: SLF001
        store._conn.executemany(  # noqa: SLF001
            "UPDATE segments SET status = ? "
            "WHERE job_id = ? AND leaf_id = ? AND seg_index = ?",
            [(status.value, job_id, lid, idx) for (lid, idx) in keys],
        )

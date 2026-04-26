"""Pipeline end-to-end tests with a stub translator."""
from __future__ import annotations

from pathlib import Path

import pytest

from booktrans.jobs import JobStatus, JobStore, SegmentStatus
from booktrans.pipeline import (PipelineConfig, create_job, materialise_output,
                                  run_job)
from booktrans.translators import StubTranslator

from .conftest import SRT_SAMPLE, make_minimal_epub


@pytest.fixture
def store(tmp_path):
    s = JobStore(tmp_path / "j.sqlite3")
    yield s
    s.close()


def test_pipeline_translates_srt_end_to_end(tmp_path, store):
    src = tmp_path / "in.srt"
    src.write_text(SRT_SAMPLE, encoding="utf-8")
    out = tmp_path / "out.srt"

    job = create_job(store, source_path=src, output_path=out,
                     target_lang="French", provider="stub", model="-")
    assert job.total_segments == 3

    final = run_job(store, job.id, translator=StubTranslator(),
                    config=PipelineConfig(batch_size=2))
    assert final.status is JobStatus.DONE
    written = out.read_text(encoding="utf-8")
    assert "TR(French):Hello world." in written
    assert "TR(French):Third one!" in written
    # Timings preserved.
    assert "00:00:01,000 --> 00:00:03,000" in written


def test_pipeline_resumes_after_crash(tmp_path, store):
    src = tmp_path / "in.srt"
    src.write_text(SRT_SAMPLE, encoding="utf-8")
    out = tmp_path / "out.srt"

    job = create_job(store, source_path=src, output_path=out,
                     target_lang="French", provider="stub", model="-")
    # Simulate partial run: claim some, mark them done by hand, leave rest.
    first = store.claim_pending(job.id, batch=2)
    store.mark_segments_done(
        job.id, [(r.leaf_id, r.seg_index, "TR(French):" + r.source_text)
                 for r in first])
    # Then pretend we crashed: leave a fake in_flight (nothing actually
    # in_flight here, but reset_in_flight is idempotent).
    store.reset_in_flight(job.id)

    final = run_job(store, job.id, translator=StubTranslator())
    assert final.status is JobStatus.DONE
    assert final.done_segments == 3
    # Pre-existing translations preserved (we did them by hand above).
    written = out.read_text(encoding="utf-8")
    assert "TR(French):Hello world." in written


def test_pipeline_partial_output_when_cancelled(tmp_path, store):
    src = tmp_path / "in.srt"
    src.write_text(SRT_SAMPLE, encoding="utf-8")
    out = tmp_path / "out.srt"

    job = create_job(store, source_path=src, output_path=out,
                     target_lang="French", provider="stub", model="-")

    class FailFastTranslator:
        name = "fail"
        def translate(self, texts, *, target_lang, source_lang=None):
            raise RuntimeError("nope")

    final = run_job(store, job.id, translator=FailFastTranslator(),
                    config=PipelineConfig(batch_size=2,
                                            max_retries_per_segment=1))
    assert final.status is JobStatus.FAILED
    # Materialise still runs implicitly via run_job → no output file; ask
    # explicitly for partial output.
    materialise_output(store, job.id)
    text = out.read_text(encoding="utf-8")
    # Source preserved for everything.
    assert "Hello world." in text
    assert "Third one!" in text


def test_pipeline_works_on_epub(tmp_path, store):
    src = tmp_path / "in.epub"
    make_minimal_epub(src, body_html="<p>One.</p><p>Two.</p>")
    out = tmp_path / "out.epub"

    job = create_job(store, source_path=src, output_path=out,
                     target_lang="French", provider="stub", model="-")
    assert job.total_segments >= 2
    final = run_job(store, job.id, translator=StubTranslator())
    assert final.status is JobStatus.DONE
    import zipfile
    with zipfile.ZipFile(out) as z:
        chapter = z.read("OEBPS/ch01.xhtml").decode("utf-8")
    assert "TR(French):One." in chapter
    assert "TR(French):Two." in chapter


def test_pipeline_cancel_stops_loop(tmp_path, store):
    src = tmp_path / "in.srt"
    src.write_text(SRT_SAMPLE, encoding="utf-8")
    out = tmp_path / "out.srt"

    job = create_job(store, source_path=src, output_path=out,
                     target_lang="French", provider="stub", model="-")
    store.set_job_status(job.id, JobStatus.CANCELLED)
    final = run_job(store, job.id, translator=StubTranslator())
    assert final.status is JobStatus.CANCELLED

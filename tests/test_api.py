"""HTTP API tests via FastAPI's TestClient."""
from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from booktrans.api import create_app
from booktrans.jobs import JobStatus, JobStore
from booktrans.pipeline import run_job
from booktrans.settings import Settings
from booktrans.translators import StubTranslator

from .conftest import SRT_SAMPLE, make_minimal_docx, make_minimal_epub


@pytest.fixture
def client(tmp_path):
    s = Settings(data_dir=tmp_path)
    s.ensure()
    store = JobStore(s.db_path)
    app = create_app(s, store=store,
                      translator_factory=lambda *_a, **_kw: StubTranslator())
    yield TestClient(app), store, s
    store.close()


def _run_job_sync(store, job_id):
    """Synchronously drive a job via the pipeline (skips the API's
    background thread so tests stay deterministic)."""
    return run_job(store, job_id, translator=StubTranslator())


def test_health(client):
    c, _, _ = client
    assert c.get("/api/health").json() == {"ok": True}


def test_providers_lists_four(client):
    c, _, _ = client
    body = c.get("/api/providers").json()
    names = {p["name"] for p in body["providers"]}
    assert names == {"openai", "gemini", "mistral", "ollama"}


def test_upload_srt_runs_to_done(client, tmp_path):
    c, store, _ = client
    upload = io.BytesIO(SRT_SAMPLE.encode("utf-8"))
    r = c.post("/api/jobs",
                files={"file": ("a.srt", upload, "text/plain")},
                data={"target_lang": "French", "provider": "stub",
                      "model": "-", "start": "false"})
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    final = _run_job_sync(store, job_id)
    assert final.status is JobStatus.DONE
    out = c.get(f"/api/jobs/{job_id}/download")
    assert out.status_code == 200
    assert b"TR(French):Hello world." in out.content


def test_upload_unsupported_type_rejected(client):
    c, _, _ = client
    r = c.post("/api/jobs",
                files={"file": ("a.pdf", io.BytesIO(b"%PDF"), "application/pdf")},
                data={"target_lang": "fr", "provider": "stub", "model": "-"})
    assert r.status_code == 415


def test_cancel_pending(client, tmp_path):
    c, store, _ = client
    # We don't actually start the run, so the job sits pending.
    upload = io.BytesIO(SRT_SAMPLE.encode("utf-8"))
    r = c.post("/api/jobs",
                files={"file": ("a.srt", upload, "text/plain")},
                data={"target_lang": "fr", "provider": "stub",
                      "model": "-", "start": "false"})
    job_id = r.json()["id"]
    r2 = c.post(f"/api/jobs/{job_id}/cancel")
    assert r2.status_code == 200
    assert r2.json()["status"] == "cancelled"


def test_list_and_get_job(client):
    c, _, _ = client
    upload = io.BytesIO(SRT_SAMPLE.encode("utf-8"))
    c.post("/api/jobs",
            files={"file": ("a.srt", upload, "text/plain")},
            data={"target_lang": "fr", "provider": "stub", "model": "-",
                  "start": "false"})
    listing = c.get("/api/jobs").json()
    assert len(listing) >= 1
    one = c.get(f"/api/jobs/{listing[0]['id']}").json()
    assert one["id"] == listing[0]["id"]


def test_download_404_when_not_ready(client):
    c, _, _ = client
    upload = io.BytesIO(SRT_SAMPLE.encode("utf-8"))
    r = c.post("/api/jobs",
                files={"file": ("a.srt", upload, "text/plain")},
                data={"target_lang": "fr", "provider": "stub", "model": "-",
                      "start": "false"})
    job_id = r.json()["id"]
    r2 = c.get(f"/api/jobs/{job_id}/download")
    assert r2.status_code == 409


def test_upload_docx_runs_to_done(client, tmp_path):
    c, store, _ = client
    src = tmp_path / "doc.docx"
    make_minimal_docx(src, paragraphs=["Hello.", "World."])
    with src.open("rb") as fh:
        r = c.post("/api/jobs",
                    files={"file": ("doc.docx", fh,
                                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                    data={"target_lang": "French", "provider": "stub",
                          "model": "-", "start": "false"})
    assert r.status_code == 201
    job_id = r.json()["id"]
    final = _run_job_sync(store, job_id)
    assert final.status is JobStatus.DONE
    dl = c.get(f"/api/jobs/{job_id}/download")
    assert dl.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dl.content)) as z:
        document = z.read("word/document.xml").decode("utf-8")
    assert "TR(French):Hello." in document


def test_upload_epub_runs_to_done(client, tmp_path):
    c, store, _ = client
    src = tmp_path / "book.epub"
    make_minimal_epub(src, body_html="<p>Hello world.</p>")
    with src.open("rb") as fh:
        r = c.post("/api/jobs",
                    files={"file": ("book.epub", fh,
                                    "application/epub+zip")},
                    data={"target_lang": "French", "provider": "stub",
                          "model": "-", "start": "false"})
    assert r.status_code == 201
    job_id = r.json()["id"]
    final = _run_job_sync(store, job_id)
    assert final.status is JobStatus.DONE

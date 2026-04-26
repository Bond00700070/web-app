"""SQLite job store tests, with a focus on resume semantics."""
from __future__ import annotations

import pytest

from booktrans.jobs import JobStatus, JobStore, SegmentStatus


@pytest.fixture
def store(tmp_path):
    s = JobStore(tmp_path / "j.sqlite3")
    yield s
    s.close()


def _new(store):
    return store.create_job(source_path="/in.srt", output_path="/out.srt",
                             target_lang="fr", source_lang=None,
                             provider="echo", model="m")


def test_create_and_fetch(store):
    j = _new(store)
    assert j.id >= 1
    assert j.status is JobStatus.PENDING
    again = store.get_job(j.id)
    assert again.id == j.id


def test_add_segments_sets_total(store):
    j = _new(store)
    n = store.add_segments(j.id, [
        ("cue::0", 0, "hello"),
        ("cue::1", 0, "world"),
    ])
    assert n == 2
    assert store.get_job(j.id).total_segments == 2


def test_claim_pending_atomically_advances_state(store):
    j = _new(store)
    store.add_segments(j.id, [("a", 0, "x"), ("a", 1, "y"), ("b", 0, "z")])
    batch = store.claim_pending(j.id, batch=2)
    assert len(batch) == 2
    again = store.claim_pending(j.id, batch=10)
    assert len(again) == 1   # only one left
    third = store.claim_pending(j.id, batch=10)
    assert third == []


def test_mark_segments_done_advances_progress(store):
    j = _new(store)
    store.add_segments(j.id, [("a", 0, "x"), ("a", 1, "y")])
    batch = store.claim_pending(j.id, batch=10)
    store.mark_segments_done(
        j.id, [(r.leaf_id, r.seg_index, "T-" + r.source_text) for r in batch])
    assert store.get_job(j.id).done_segments == 2
    rows = store.list_segments(j.id)
    assert all(r.status is SegmentStatus.DONE for r in rows)


def test_reset_in_flight_recovers_after_crash(store):
    j = _new(store)
    store.add_segments(j.id, [("a", 0, "x"), ("a", 1, "y")])
    store.claim_pending(j.id, batch=2)
    # simulate crash: nothing got marked done. Reopen / recover.
    moved = store.reset_in_flight(j.id)
    assert moved == 2
    again = store.claim_pending(j.id, batch=2)
    assert len(again) == 2


def test_set_job_status_transitions_set_timestamps(store):
    j = _new(store)
    r = store.set_job_status(j.id, JobStatus.RUNNING)
    assert r.started_at is not None
    r = store.set_job_status(j.id, JobStatus.DONE)
    assert r.finished_at is not None


def test_persistence_across_reopens(tmp_path):
    s1 = JobStore(tmp_path / "p.sqlite3")
    j = s1.create_job(source_path="/a", output_path="/b", target_lang="fr",
                       source_lang=None, provider="echo", model="m")
    s1.add_segments(j.id, [("a", 0, "x")])
    s1.close()
    s2 = JobStore(tmp_path / "p.sqlite3")
    again = s2.get_job(j.id)
    assert again.total_segments == 1
    rows = s2.list_segments(j.id)
    assert len(rows) == 1


def test_unknown_job_raises(store):
    with pytest.raises(KeyError):
        store.get_job(9999)

"""SQLite job + segment store. Designed for crash-safe resume.

Status machine:
  job:     pending → running → (done | failed | cancelled)
  segment: pending → in_flight → (done | failed)

After a crash, `resume_running()` flips any `in_flight` segments back
to `pending` so they get retried. The translator pulls pending segments
in `(leaf_id, index)` order so output is deterministic.
"""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable, List, Optional


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SegmentStatus(str, Enum):
    PENDING = "pending"
    IN_FLIGHT = "in_flight"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Job:
    id: int
    source_path: str
    output_path: str
    target_lang: str
    source_lang: Optional[str]
    provider: str
    model: str
    status: JobStatus
    total_segments: int
    done_segments: int
    error: Optional[str]
    created_at: float
    started_at: Optional[float]
    finished_at: Optional[float]


@dataclass
class SegmentRow:
    job_id: int
    leaf_id: str
    seg_index: int
    source_text: str
    translated_text: Optional[str]
    status: SegmentStatus
    retries: int


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_path TEXT NOT NULL,
    output_path TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    source_lang TEXT,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL,
    total_segments INTEGER NOT NULL DEFAULT 0,
    done_segments INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);

CREATE TABLE IF NOT EXISTS segments (
    job_id INTEGER NOT NULL,
    leaf_id TEXT NOT NULL,
    seg_index INTEGER NOT NULL,
    source_text TEXT NOT NULL,
    translated_text TEXT,
    status TEXT NOT NULL,
    retries INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (job_id, leaf_id, seg_index),
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

CREATE INDEX IF NOT EXISTS segments_status_idx
    ON segments(job_id, status);
"""


class JobStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path),
                                     check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        with self._conn:
            self._conn.executescript(_SCHEMA)

    # --- jobs ---------------------------------------------------------

    def create_job(self, *, source_path: str, output_path: str,
                   target_lang: str, source_lang: Optional[str],
                   provider: str, model: str) -> Job:
        now = time.time()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO jobs (source_path, output_path, target_lang, "
                " source_lang, provider, model, status, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (source_path, output_path, target_lang, source_lang,
                 provider, model, JobStatus.PENDING.value, now),
            )
            job_id = cur.lastrowid
        return self.get_job(job_id)

    def get_job(self, job_id: int) -> Job:
        row = self._conn.execute(
            "SELECT * FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"unknown job {job_id}")
        return _job_from_row(row)

    def list_jobs(self, *, limit: int = 100) -> List[Job]:
        rows = self._conn.execute(
            "SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_job_from_row(r) for r in rows]

    def set_job_status(self, job_id: int, status: JobStatus, *,
                       error: Optional[str] = None) -> Job:
        now = time.time()
        with self._conn:
            if status is JobStatus.RUNNING:
                self._conn.execute(
                    "UPDATE jobs SET status = ?, started_at = COALESCE(started_at, ?) "
                    "WHERE id = ?", (status.value, now, job_id))
            elif status in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED):
                self._conn.execute(
                    "UPDATE jobs SET status = ?, error = ?, finished_at = ? "
                    "WHERE id = ?", (status.value, error, now, job_id))
            else:
                self._conn.execute(
                    "UPDATE jobs SET status = ?, error = ? WHERE id = ?",
                    (status.value, error, job_id))
        return self.get_job(job_id)

    # --- segments -----------------------------------------------------

    def add_segments(self, job_id: int,
                     rows: Iterable[tuple[str, int, str]]) -> int:
        """Insert (leaf_id, seg_index, source_text) triples."""
        rows = list(rows)
        if not rows:
            with self._conn:
                self._conn.execute(
                    "UPDATE jobs SET total_segments = 0 WHERE id = ?",
                    (job_id,))
            return 0
        with self._conn:
            self._conn.executemany(
                "INSERT INTO segments "
                "(job_id, leaf_id, seg_index, source_text, status) "
                "VALUES (?,?,?,?,?)",
                [(job_id, lid, idx, txt, SegmentStatus.PENDING.value)
                 for (lid, idx, txt) in rows],
            )
            self._conn.execute(
                "UPDATE jobs SET total_segments = ? WHERE id = ?",
                (len(rows), job_id))
        return len(rows)

    def claim_pending(self, job_id: int, *, batch: int) -> List[SegmentRow]:
        """Atomically transition up to `batch` segments to in_flight."""
        with self._conn:
            rows = self._conn.execute(
                "SELECT job_id, leaf_id, seg_index, source_text, "
                "translated_text, status, retries FROM segments "
                "WHERE job_id = ? AND status = ? "
                "ORDER BY leaf_id, seg_index LIMIT ?",
                (job_id, SegmentStatus.PENDING.value, batch),
            ).fetchall()
            for r in rows:
                self._conn.execute(
                    "UPDATE segments SET status = ? "
                    "WHERE job_id = ? AND leaf_id = ? AND seg_index = ?",
                    (SegmentStatus.IN_FLIGHT.value,
                     job_id, r["leaf_id"], r["seg_index"]),
                )
        return [_seg_from_row(r) for r in rows]

    def mark_segments_done(self, job_id: int,
                           updates: Iterable[tuple[str, int, str]]) -> None:
        """updates = (leaf_id, seg_index, translated_text)."""
        updates = list(updates)
        if not updates:
            return
        with self._conn:
            self._conn.executemany(
                "UPDATE segments SET status = ?, translated_text = ? "
                "WHERE job_id = ? AND leaf_id = ? AND seg_index = ?",
                [(SegmentStatus.DONE.value, txt, job_id, lid, idx)
                 for (lid, idx, txt) in updates],
            )
            self._conn.execute(
                "UPDATE jobs SET done_segments = "
                " (SELECT COUNT(*) FROM segments "
                "  WHERE job_id = ? AND status = ?) "
                "WHERE id = ?",
                (job_id, SegmentStatus.DONE.value, job_id),
            )

    def mark_segments_failed(self, job_id: int,
                             keys: Iterable[tuple[str, int]]) -> None:
        keys = list(keys)
        if not keys:
            return
        with self._conn:
            self._conn.executemany(
                "UPDATE segments SET status = ?, retries = retries + 1 "
                "WHERE job_id = ? AND leaf_id = ? AND seg_index = ?",
                [(SegmentStatus.FAILED.value, job_id, lid, idx)
                 for (lid, idx) in keys],
            )

    def reset_in_flight(self, job_id: int) -> int:
        """Crash recovery: in_flight → pending."""
        with self._conn:
            cur = self._conn.execute(
                "UPDATE segments SET status = ? "
                "WHERE job_id = ? AND status = ?",
                (SegmentStatus.PENDING.value, job_id,
                 SegmentStatus.IN_FLIGHT.value),
            )
        return cur.rowcount

    def list_segments(self, job_id: int) -> List[SegmentRow]:
        rows = self._conn.execute(
            "SELECT job_id, leaf_id, seg_index, source_text, "
            "translated_text, status, retries FROM segments "
            "WHERE job_id = ? ORDER BY leaf_id, seg_index",
            (job_id,),
        ).fetchall()
        return [_seg_from_row(r) for r in rows]

    def close(self) -> None:
        self._conn.close()


def _job_from_row(row: sqlite3.Row) -> Job:
    return Job(
        id=row["id"],
        source_path=row["source_path"],
        output_path=row["output_path"],
        target_lang=row["target_lang"],
        source_lang=row["source_lang"],
        provider=row["provider"],
        model=row["model"],
        status=JobStatus(row["status"]),
        total_segments=row["total_segments"],
        done_segments=row["done_segments"],
        error=row["error"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def _seg_from_row(row: sqlite3.Row) -> SegmentRow:
    return SegmentRow(
        job_id=row["job_id"],
        leaf_id=row["leaf_id"],
        seg_index=row["seg_index"],
        source_text=row["source_text"],
        translated_text=row["translated_text"],
        status=SegmentStatus(row["status"]),
        retries=row["retries"],
    )

"""SQLite run history for CronPilot."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    finished_at INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL,
    exit_code INTEGER,
    timed_out INTEGER NOT NULL DEFAULT 0,
    output TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_job ON runs (job, started_at);
"""


class History:
    def __init__(self, path: str):
        self.path = path
        self.init()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def init(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def record(
        self,
        job: str,
        started_at: int,
        finished_at: int,
        duration_ms: int,
        exit_code: Optional[int],
        timed_out: bool,
        output: str,
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO runs "
                "(job, started_at, finished_at, duration_ms, exit_code, timed_out, output) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    job,
                    started_at,
                    finished_at,
                    duration_ms,
                    exit_code,
                    1 if timed_out else 0,
                    output,
                ),
            )
            return cur.lastrowid

    def recent(
        self, job: Optional[str] = None, limit: int = 20
    ) -> List[Dict[str, Any]]:
        limit = max(1, min(int(limit), 200))
        with self.connect() as conn:
            if job:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE job = ? "
                    "ORDER BY started_at DESC, id DESC LIMIT ?",
                    (job, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM runs ORDER BY started_at DESC, id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(row) for row in rows]

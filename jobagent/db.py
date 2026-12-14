from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    dedupe_key  TEXT NOT NULL,
    source      TEXT NOT NULL,
    title       TEXT NOT NULL,
    company     TEXT,
    location    TEXT,
    url         TEXT NOT NULL,
    description TEXT,
    posted_at   TEXT,
    tags        TEXT,
    salary      TEXT,
    fetched_at  TEXT NOT NULL,
    score       REAL,
    score_reason TEXT,
    status      TEXT NOT NULL DEFAULT 'new'
);
CREATE INDEX IF NOT EXISTS idx_jobs_dedupe ON jobs(dedupe_key);
CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(score);
"""

VALID_STATUS = {"new", "shortlisted", "skipped", "applied"}


def connect(path: Path | str) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _row_to_job(row: sqlite3.Row) -> Job:
    job = Job(
        title=row["title"], company=row["company"] or "", url=row["url"], source=row["source"],
        location=row["location"] or "", description=row["description"] or "",
        posted_at=row["posted_at"] or "", tags=json.loads(row["tags"] or "[]"),
        salary=row["salary"] or "", score=row["score"], score_reason=row["score_reason"] or "",
        status=row["status"],
    )
    return job


def add_jobs(conn: sqlite3.Connection, jobs: list[Job]) -> tuple[int, int]:
    """Insert new jobs. Returns (new, duplicates). Existing rows keep their score/status."""
    new = dup = 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for job in jobs:
        if not job.url or not job.title:
            continue
        exists = conn.execute(
            "SELECT id, description FROM jobs WHERE id = ? OR dedupe_key = ?",
            (job.id, job.dedupe_key),
        ).fetchone()
        if exists:
            dup += 1
            # same job seen again with a fuller description (e.g. email alert first, API later)
            if not (exists["description"] or "").strip() and job.description.strip():
                conn.execute("UPDATE jobs SET description = ? WHERE id = ?", (job.description, exists["id"]))
            continue
        conn.execute(
            """INSERT INTO jobs (id, dedupe_key, source, title, company, location, url, description,
                                 posted_at, tags, salary, fetched_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (job.id, job.dedupe_key, job.source, job.title, job.company, job.location, job.url,
             job.description, job.posted_at, json.dumps(job.tags), job.salary, now),
        )
        new += 1
    conn.commit()
    return new, dup


def jobs_to_score(conn: sqlite3.Connection, rescore: bool = False) -> list[tuple[str, Job]]:
    where = "" if rescore else "WHERE score IS NULL"
    rows = conn.execute(f"SELECT * FROM jobs {where}").fetchall()
    return [(r["id"], _row_to_job(r)) for r in rows]


def save_score(conn: sqlite3.Connection, job_id: str, score: float, reason: str) -> None:
    conn.execute("UPDATE jobs SET score = ?, score_reason = ? WHERE id = ?", (score, reason, job_id))
    conn.commit()


def top_jobs(conn: sqlite3.Connection, min_score: float = 0, limit: int = 20,
             status: str | None = None) -> list[tuple[str, Job]]:
    sql, args = "SELECT * FROM jobs WHERE score IS NOT NULL AND score >= ?", [min_score]
    if status:
        sql += " AND status = ?"
        args.append(status)
    sql += " ORDER BY score DESC, fetched_at DESC LIMIT ?"
    args.append(limit)
    return [(r["id"], _row_to_job(r)) for r in conn.execute(sql, args).fetchall()]


def get_job(conn: sqlite3.Connection, job_id: str) -> tuple[str, Job] | None:
    row = conn.execute("SELECT * FROM jobs WHERE id LIKE ?", (job_id + "%",)).fetchone()
    return (row["id"], _row_to_job(row)) if row else None


def set_status(conn: sqlite3.Connection, job_id: str, status: str) -> bool:
    if status not in VALID_STATUS:
        raise ValueError(f"status must be one of {sorted(VALID_STATUS)}")
    cur = conn.execute("UPDATE jobs SET status = ? WHERE id LIKE ?", (status, job_id + "%"))
    conn.commit()
    return cur.rowcount > 0

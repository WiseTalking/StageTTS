"""SQLite-backed job log so task state survives backend restarts."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Optional

_DB_LOCK = None


def _db_path() -> Path:
    from backend import config

    path = Path(config.WORKSPACE_DIR) / ".jobs.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_db_path()), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            kind TEXT NOT NULL,
            path TEXT,
            status TEXT NOT NULL,
            message TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            finished_at REAL
        )
        """
    )
    return conn


def record_start(project_id: str, kind: str, path: str) -> str:
    job_id = uuid.uuid4().hex[:12]
    now = time.time()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO jobs (id, project_id, kind, path, status, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'running', ?, ?)",
            (job_id, project_id, kind, path, now, now),
        )
    return job_id


def record_finish(job_id: str, status: str, message: str = "") -> None:
    now = time.time()
    with _connect() as conn:
        conn.execute(
            "UPDATE jobs SET status = ?, message = ?, updated_at = ?, finished_at = ? WHERE id = ?",
            (status, message[:500], now, now, job_id),
        )


def mark_interrupted() -> int:
    """在启动时把上次遗留的 running 任务标为 interrupted。"""
    now = time.time()
    with _connect() as conn:
        cursor = conn.execute(
            "UPDATE jobs SET status = 'interrupted', message = 'backend restarted', updated_at = ?"
            " WHERE status = 'running'",
            (now,),
        )
        return cursor.rowcount or 0


def list_jobs(project_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
    query = "SELECT * FROM jobs"
    params: list[Any] = []
    if project_id:
        query += " WHERE project_id = ?"
        params.append(project_id)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(max(1, min(200, limit)))
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [
        {
            "id": row["id"],
            "project_id": row["project_id"],
            "kind": row["kind"],
            "path": row["path"],
            "status": row["status"],
            "message": row["message"] or "",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "finished_at": row["finished_at"],
            "duration": round((row["finished_at"] or row["updated_at"]) - row["created_at"], 1),
        }
        for row in rows
    ]

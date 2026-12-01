"""Database access for jobs."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..core.errors import Conflict, NotFound

NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["payload"] = json.loads(d.pop("payload_json") or "{}")
    d["result"] = json.loads(d.pop("result_json")) if d.get("result_json") else None
    d["depends_on"] = json.loads(d["depends_on"]) if d.get("depends_on") else []
    return d


def create_job(
    conn: sqlite3.Connection,
    job_type: str,
    payload: dict[str, Any],
    depends_on: list[str] | None = None,
    batch_id: str | None = None,
) -> str:
    job_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO jobs (id, type, payload_json, depends_on, batch_id) VALUES (?, ?, ?, ?, ?)",
        (job_id, job_type, json.dumps(payload), json.dumps(depends_on or []), batch_id),
    )
    return job_id


def get_job(conn: sqlite3.Connection, job_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise NotFound("job_not_found")
    return row_to_dict(row)


def list_jobs(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    """Active jobs first (oldest first), then the most recent finished ones."""
    active = conn.execute(
        "SELECT * FROM jobs WHERE status IN ('queued', 'running') ORDER BY created_at"
    ).fetchall()
    recent = conn.execute(
        "SELECT * FROM jobs WHERE status NOT IN ('queued', 'running') "
        "ORDER BY finished_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [row_to_dict(r) for r in [*active, *recent]]


def find_jobs(
    conn: sqlite3.Connection, job_type: str, statuses: tuple[str, ...], **payload: str
) -> list[dict[str, Any]]:
    """Jobs of a type whose payload matches all given fields, newest first."""
    marks = ", ".join("?" for _ in statuses)
    sql = f"SELECT * FROM jobs WHERE type = ? AND status IN ({marks})"
    params: list[Any] = [job_type, *statuses]
    for key, value in payload.items():
        sql += f" AND json_extract(payload_json, '$.{key}') = ?"
        params.append(value)
    sql += " ORDER BY created_at DESC"
    return [row_to_dict(r) for r in conn.execute(sql, params).fetchall()]


def requeue_interrupted(conn: sqlite3.Connection) -> int:
    """Jobs left 'running' by a previous app session start over."""
    return conn.execute(
        "UPDATE jobs SET status = 'queued', progress = 0, eta_s = NULL, started_at = NULL "
        "WHERE status = 'running'"
    ).rowcount


def queued_jobs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at")
    return [row_to_dict(r) for r in rows.fetchall()]


def statuses(conn: sqlite3.Connection, job_ids: list[str]) -> dict[str, str]:
    if not job_ids:
        return {}
    marks = ", ".join("?" for _ in job_ids)
    rows = conn.execute(f"SELECT id, status FROM jobs WHERE id IN ({marks})", job_ids)
    return {r["id"]: r["status"] for r in rows.fetchall()}


def mark_running(conn: sqlite3.Connection, job_id: str) -> None:
    conn.execute(
        f"UPDATE jobs SET status = 'running', started_at = {NOW}, attempts = attempts + 1, "
        "progress = 0, eta_s = NULL, error_code = NULL, error_message = NULL WHERE id = ?",
        (job_id,),
    )


def set_progress(
    conn: sqlite3.Connection, job_id: str, progress: float, eta_s: float | None
) -> None:
    conn.execute(
        "UPDATE jobs SET progress = ?, eta_s = ? WHERE id = ? AND status = 'running'",
        (progress, eta_s, job_id),
    )


def finish(
    conn: sqlite3.Connection,
    job_id: str,
    status: str,
    result: dict[str, Any] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    conn.execute(
        f"UPDATE jobs SET status = ?, finished_at = {NOW}, eta_s = NULL, result_json = ?, "
        "error_code = ?, error_message = ?, "
        "progress = CASE WHEN ? = 'done' THEN 1 ELSE progress END "
        "WHERE id = ?",
        (
            status,
            json.dumps(result) if result is not None else None,
            error_code,
            error_message,
            status,
            job_id,
        ),
    )


def dependents(conn: sqlite3.Connection, job_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM jobs WHERE EXISTS "
        "(SELECT 1 FROM json_each(jobs.depends_on) WHERE json_each.value = ?)",
        (job_id,),
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def requeue(conn: sqlite3.Connection, job_id: str) -> None:
    job = get_job(conn, job_id)
    if job["status"] not in ("failed", "cancelled"):
        raise Conflict("job_not_retryable")
    conn.execute(
        "UPDATE jobs SET status = 'queued', progress = 0, eta_s = NULL, error_code = NULL, "
        "error_message = NULL, result_json = NULL, started_at = NULL, finished_at = NULL "
        "WHERE id = ?",
        (job_id,),
    )


def set_payload(conn: sqlite3.Connection, job_id: str, payload: dict[str, Any]) -> None:
    conn.execute("UPDATE jobs SET payload_json = ? WHERE id = ?", (json.dumps(payload), job_id))


def requeue_running(conn: sqlite3.Connection, job_id: str) -> None:
    """Put a job that just stopped back in the queue (automatic retry)."""
    conn.execute(
        "UPDATE jobs SET status = 'queued', progress = 0, eta_s = NULL, started_at = NULL "
        "WHERE id = ? AND status = 'running'",
        (job_id,),
    )

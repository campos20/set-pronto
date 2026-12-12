"""Database access for setlists and their items."""

from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from ..core.errors import NotFound

NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
FIELDS = {"name", "between_songs", "gap_s", "target_lufs", "target_tp"}


def create(conn: sqlite3.Connection, name: str) -> str:
    setlist_id = uuid.uuid4().hex
    conn.execute("INSERT INTO setlists (id, name) VALUES (?, ?)", (setlist_id, name))
    return setlist_id


def get(conn: sqlite3.Connection, setlist_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM setlists WHERE id = ?", (setlist_id,)).fetchone()
    if row is None:
        raise NotFound("setlist_not_found")
    return row


def list_all(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM setlists ORDER BY updated_at DESC").fetchall()


def update(conn: sqlite3.Connection, setlist_id: str, fields: dict[str, Any]) -> None:
    fields = {k: v for k, v in fields.items() if k in FIELDS and v is not None}
    get(conn, setlist_id)
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(
        f"UPDATE setlists SET {sets}, updated_at = {NOW} WHERE id = ?",
        (*fields.values(), setlist_id),
    )


def touch(conn: sqlite3.Connection, setlist_id: str) -> None:
    conn.execute(f"UPDATE setlists SET updated_at = {NOW} WHERE id = ?", (setlist_id,))


def delete(conn: sqlite3.Connection, setlist_id: str) -> None:
    if conn.execute("DELETE FROM setlists WHERE id = ?", (setlist_id,)).rowcount == 0:
        raise NotFound("setlist_not_found")


def items(conn: sqlite3.Connection, setlist_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM setlist_items WHERE setlist_id = ? ORDER BY position", (setlist_id,)
    ).fetchall()


def get_item(conn: sqlite3.Connection, setlist_id: str, item_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM setlist_items WHERE setlist_id = ? AND id = ?", (setlist_id, item_id)
    ).fetchone()
    if row is None:
        raise NotFound("setlist_item_not_found")
    return row


def replace_items(conn: sqlite3.Connection, setlist_id: str, entries: list[dict[str, Any]]) -> None:
    """Set the full ordered list. Entries with an existing item `id` keep it (stable for the UI)."""
    get(conn, setlist_id)
    known = {r["song_id"] for r in conn.execute("SELECT id AS song_id FROM songs").fetchall()}
    for e in entries:
        if e["song_id"] not in known:
            raise NotFound("song_not_found")
    conn.execute("BEGIN")
    try:
        conn.execute("DELETE FROM setlist_items WHERE setlist_id = ?", (setlist_id,))
        for position, e in enumerate(entries):
            conn.execute(
                "INSERT INTO setlist_items (id, setlist_id, song_id, position, between_override) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    e.get("id") or uuid.uuid4().hex,
                    setlist_id,
                    e["song_id"],
                    position,
                    e.get("between_override"),
                ),
            )
        touch(conn, setlist_id)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def duplicate(conn: sqlite3.Connection, setlist_id: str, name: str) -> str:
    src = get(conn, setlist_id)
    new_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO setlists (id, name, between_songs, gap_s, target_lufs, target_tp) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (new_id, name, src["between_songs"], src["gap_s"], src["target_lufs"], src["target_tp"]),
    )
    replace_items(
        conn,
        new_id,
        [
            {"song_id": r["song_id"], "between_override": r["between_override"]}
            for r in items(conn, setlist_id)
        ],
    )
    return new_id


def count_for_song(conn: sqlite3.Connection, song_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(DISTINCT setlist_id) AS n FROM setlist_items WHERE song_id = ?", (song_id,)
    ).fetchone()
    return int(row["n"])


def names_for_song(conn: sqlite3.Connection, song_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM setlists WHERE id IN "
        "(SELECT setlist_id FROM setlist_items WHERE song_id = ?) ORDER BY name",
        (song_id,),
    ).fetchall()
    return [r["name"] for r in rows]

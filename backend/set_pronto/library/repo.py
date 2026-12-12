"""Database access for sources, songs and separations."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..core.errors import NotFound
from .audio import AudioInfo

SONG_FIELDS = {
    "title",
    "artist",
    "separation_mode",
    "quality",
    "pitch_semitones",
    "tempo_ratio",
    "preserve_formants",
    "edits_json",
    "stem_volumes_json",
    "practice_json",
    "key_json",
}


def upsert_source(
    conn: sqlite3.Connection,
    sha256: str,
    ext: str,
    original_filename: str,
    origin: str,
    info: AudioInfo,
    origin_url: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO sources (sha256, ext, original_filename, origin, origin_url,
                                duration_s, sample_rate, channels)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (sha256) DO NOTHING""",
        (
            sha256,
            ext,
            original_filename,
            origin,
            origin_url,
            info.duration_s,
            info.sample_rate,
            info.channels,
        ),
    )


def get_source(conn: sqlite3.Connection, sha256: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sources WHERE sha256 = ?", (sha256,)).fetchone()
    if row is None:
        raise NotFound("source_not_found")
    return row


def find_song_by_source(conn: sqlite3.Connection, sha256: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM songs WHERE source_sha256 = ? ORDER BY created_at LIMIT 1", (sha256,)
    ).fetchone()


def create_song(
    conn: sqlite3.Connection, source_sha256: str, title: str, artist: str | None
) -> str:
    song_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO songs (id, source_sha256, title, artist) VALUES (?, ?, ?, ?)",
        (song_id, source_sha256, title, artist),
    )
    return song_id


def get_song(conn: sqlite3.Connection, song_id: str) -> sqlite3.Row:
    row = conn.execute(
        """SELECT songs.*, sources.ext, sources.duration_s, sources.original_filename
           FROM songs JOIN sources ON sources.sha256 = songs.source_sha256
           WHERE songs.id = ?""",
        (song_id,),
    ).fetchone()
    if row is None:
        raise NotFound("song_not_found")
    return row


def list_songs(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT songs.*, sources.ext, sources.duration_s, sources.original_filename
           FROM songs JOIN sources ON sources.sha256 = songs.source_sha256
           ORDER BY songs.created_at DESC"""
    ).fetchall()


def update_song(conn: sqlite3.Connection, song_id: str, fields: dict[str, Any]) -> None:
    fields = {k: v for k, v in fields.items() if k in SONG_FIELDS and v is not None}
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields)
    cur = conn.execute(
        f"UPDATE songs SET {sets}, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?",
        (*fields.values(), song_id),
    )
    if cur.rowcount == 0:
        raise NotFound("song_not_found")


def delete_song(conn: sqlite3.Connection, song_id: str) -> None:
    if conn.execute("DELETE FROM songs WHERE id = ?", (song_id,)).rowcount == 0:
        raise NotFound("song_not_found")


def get_separation(
    conn: sqlite3.Connection, source_sha256: str, model_id: str, model_version: str
) -> dict[str, str] | None:
    """Stems {name: path relative to the library} of a finished separation, or None."""
    row = conn.execute(
        """SELECT stems_json FROM separations
           WHERE source_sha256 = ? AND model_id = ? AND model_version = ? AND status = 'done'""",
        (source_sha256, model_id, model_version),
    ).fetchone()
    return json.loads(row["stems_json"]) if row else None


def save_separation(
    conn: sqlite3.Connection,
    source_sha256: str,
    model_id: str,
    model_version: str,
    stems: dict[str, str],
) -> None:
    conn.execute(
        """INSERT INTO separations (source_sha256, model_id, model_version, status, stems_json)
           VALUES (?, ?, ?, 'done', ?)
           ON CONFLICT (source_sha256, model_id, model_version)
           DO UPDATE SET status = 'done', stems_json = excluded.stems_json""",
        (source_sha256, model_id, model_version, json.dumps(stems)),
    )

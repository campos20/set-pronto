"""Import a local audio file into the library (copy, metadata, waveform)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from ...core.errors import AppError
from ...core.hashing import sha256_file
from ...library import audio
from ...library import repo as library_repo


def run(ctx) -> dict[str, Any]:
    src = Path(ctx.payload["path"])
    if not src.is_file():
        raise AppError("file_not_found", str(src))
    ext = src.suffix.lower()
    if ext not in audio.SUPPORTED_EXTENSIONS:
        raise AppError("unsupported_format", ext)

    sha = sha256_file(src, lambda f: ctx.progress(0.4 * f))
    existing = library_repo.find_song_by_source(ctx.conn, sha)
    if existing is not None:
        ctx.progress(1.0)
        return {"song_id": existing["id"], "duplicate": True}

    dest = ctx.paths.source_file(sha, ext)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        shutil.copyfile(src, tmp)
        tmp.replace(dest)
    ctx.progress(0.55)

    info = audio.probe(dest)
    if info.duration_s <= 0.5:
        raise AppError("audio_too_short")
    title, artist = audio.read_tags(dest)
    ctx.progress(0.65)

    audio.write_peaks(dest, ctx.paths.peaks_file(f"source-{sha}"))
    ctx.progress(0.95)

    library_repo.upsert_source(ctx.conn, sha, ext, src.name, "file", info)
    song_id = library_repo.create_song(ctx.conn, sha, title or src.stem, artist)
    ctx.progress(1.0)
    return {"song_id": song_id, "duplicate": False}

"""Import a local audio file into the library (copy, metadata, waveform)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from ...core.errors import AppError
from ...core.hashing import sha256_file
from ...library import audio
from ...library import repo as library_repo
from .. import repo as jobs_repo


def import_path(
    ctx,
    src: Path,
    origin: str = "file",
    origin_url: str | None = None,
    title: str | None = None,
    artist: str | None = None,
    start: float = 0.0,
) -> dict[str, Any]:
    """Copy an audio file into the library and create a song (progress from `start` to 1)."""

    def step(f: float) -> None:
        ctx.progress(start + (1 - start) * f)

    if not src.is_file():
        raise AppError("file_not_found", str(src))
    ext = src.suffix.lower()
    if ext not in audio.SUPPORTED_EXTENSIONS:
        raise AppError("unsupported_format", ext)

    sha = sha256_file(src, lambda f: step(0.4 * f))
    existing = library_repo.find_song_by_source(ctx.conn, sha)
    if existing is not None:
        step(1.0)
        return {"song_id": existing["id"], "duplicate": True}

    dest = ctx.paths.source_file(sha, ext)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        shutil.copyfile(src, tmp)
        tmp.replace(dest)
    step(0.55)

    info = audio.probe(dest)
    if info.duration_s <= 0.5:
        raise AppError("audio_too_short")
    tag_title, tag_artist = audio.read_tags(dest)
    title = title or tag_title or src.stem
    artist = artist or tag_artist
    step(0.65)

    audio.write_peaks(dest, ctx.paths.peaks_file(f"source-{sha}"))
    step(0.95)

    library_repo.upsert_source(ctx.conn, sha, ext, src.name, origin, info, origin_url=origin_url)
    song_id = library_repo.create_song(ctx.conn, sha, title, artist)
    # Beat detection runs as its own (light) job; the scheduler picks it up on its next pass.
    if not ctx.paths.peaks_file(f"beats-{sha}").is_file():
        jobs_repo.create_job(
            ctx.conn, "analyze", {"source_sha256": sha, "song_id": song_id, "label": title}
        )
    step(1.0)
    return {"song_id": song_id, "duplicate": False}


def run(ctx) -> dict[str, Any]:
    return import_path(ctx, Path(ctx.payload["path"]))

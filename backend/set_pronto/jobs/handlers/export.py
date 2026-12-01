"""Export a prepared setlist as numbered files ("01 - Title.wav") in a folder named after it."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from ...core.binaries import find_tool
from ...core.errors import AppError
from ...core.selfcmd import no_window_kwargs
from ...setlists.service import safe_filename

CODECS = {
    "wav24": (".wav", ["-c:a", "pcm_s24le", "-ar", "44100"]),
    "wav16": (".wav", ["-af", "aresample=osr=44100:dither_method=triangular", "-c:a", "pcm_s16le"]),
    "wav48": (".wav", ["-c:a", "pcm_s24le", "-ar", "48000"]),
    "mp3": (".mp3", ["-c:a", "libmp3lame", "-b:a", "320k", "-ar", "44100"]),
}


def run(ctx) -> dict[str, Any]:
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise AppError("export_failed", "ffmpeg not available")
    ext, args = CODECS[ctx.payload["format"]]
    folder = Path(ctx.payload["dest_dir"]) / ctx.payload["name"]
    if folder.exists() and any(folder.iterdir()):
        n = 2
        while (Path(ctx.payload["dest_dir"]) / f"{ctx.payload['name']} ({n})").exists():
            n += 1
        folder = Path(ctx.payload["dest_dir"]) / f"{ctx.payload['name']} ({n})"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AppError("export_folder_unwritable", str(exc)) from exc
    files = ctx.payload["files"]
    written = []
    for i, f in enumerate(files, start=1):
        dest = folder / f"{i:02d} - {safe_filename(f['title'])}{ext}"
        tmp = dest.with_name(dest.stem + ".part" + ext)
        cmd = [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-i",
            f["path"],
            *args,
            "-metadata",
            f"title={f['title']}",
            "-metadata",
            f"track={i}/{len(files)}",
            str(tmp),
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=600, **no_window_kwargs())
        except subprocess.CalledProcessError as exc:
            tmp.unlink(missing_ok=True)
            raise AppError("export_failed", exc.stderr.decode("utf-8", "replace")[-300:]) from exc
        tmp.replace(dest)
        written.append(dest.name)
        ctx.progress(i / len(files))
    return {"folder": str(folder), "files": written}

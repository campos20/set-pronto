"""Export a prepared setlist as numbered files ("01 - Title.wav") in a folder named after it.

With stems, every stems-mode song also gets a folder ("01 - Title/01 - Title - Drums.wav") with each
stem at its volume in the show mix, so the stems sum to the song.

Songs the user left out are not in the payload; the others keep their number in the show.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from ...core.binaries import find_tool
from ...core.errors import AppError
from ...core.selfcmd import no_window_kwargs
from ...setlists.service import safe_filename

# format -> (extension, audio filters, codec arguments)
CODECS: dict[str, tuple[str, list[str], list[str]]] = {
    "wav24": (".wav", [], ["-c:a", "pcm_s24le", "-ar", "44100"]),
    "wav16": (".wav", ["aresample=osr=44100:dither_method=triangular"], ["-c:a", "pcm_s16le"]),
    "wav48": (".wav", [], ["-c:a", "pcm_s24le", "-ar", "48000"]),
    "mp3": (".mp3", [], ["-c:a", "libmp3lame", "-b:a", "320k", "-ar", "44100"]),
}


def _encode(
    ffmpeg: str,
    fmt: str,
    src: str,
    dest: Path,
    title: str,
    track: str,
    volume: float = 1.0,
) -> None:
    ext, filters, codec = CODECS[fmt]
    if abs(volume - 1.0) > 1e-6:
        filters = [f"volume={volume:.4f}", *filters]  # before dithering
    tmp = dest.with_name(dest.stem + ".part" + ext)
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-y",
        "-i",
        src,
        *(["-af", ",".join(filters)] if filters else []),
        *codec,
        "-metadata",
        f"title={title}",
        "-metadata",
        f"track={track}",
        str(tmp),
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=600, **no_window_kwargs())
    except subprocess.CalledProcessError as exc:
        tmp.unlink(missing_ok=True)
        raise AppError("export_failed", exc.stderr.decode("utf-8", "replace")[-300:]) from exc
    tmp.replace(dest)


def run(ctx) -> dict[str, Any]:
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise AppError("export_failed", "ffmpeg not available")
    fmt = ctx.payload["format"]
    ext = CODECS[fmt][0]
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
    steps = sum(1 + len(f.get("stems") or []) for f in files) or 1
    done = 0
    written = []
    total = ctx.payload.get("total", len(files))
    for i, f in enumerate(files, start=1):
        number = f.get("number", i)  # jobs queued by an older version carry no numbers
        name = f"{number:02d} - {safe_filename(f['title'])}"
        track = f"{number}/{total}"
        _encode(ffmpeg, fmt, f["path"], folder / f"{name}{ext}", f["title"], track)
        written.append(f"{name}{ext}")
        done += 1
        ctx.progress(done / steps)
        if f.get("stems"):
            stem_dir = folder / name
            stem_dir.mkdir(exist_ok=True)
            for stem in f["stems"]:
                dest = stem_dir / f"{name} - {stem['label']}{ext}"
                title = f"{f['title']} ({stem['label']})"
                _encode(ffmpeg, fmt, stem["path"], dest, title, track, stem["volume"])
                written.append(f"{name}/{dest.name}")
                done += 1
                ctx.progress(done / steps)
    return {"folder": str(folder), "files": written}

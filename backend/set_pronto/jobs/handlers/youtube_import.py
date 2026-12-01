"""Import a song from a YouTube link: download the audio, then the regular import."""

from __future__ import annotations

import shutil
from typing import Any

from ...youtube.download import download_audio
from .import_audio import import_path


def run(ctx) -> dict[str, Any]:
    work = ctx.paths.cache / "downloads" / ctx.job_id
    shutil.rmtree(work, ignore_errors=True)
    try:
        dl = download_audio(ctx.paths, ctx.payload["url"], work, lambda f: ctx.progress(0.8 * f))
        result = import_path(
            ctx,
            dl.path,
            origin="youtube",
            origin_url=dl.url,
            title=dl.title,
            artist=dl.artist,
            start=0.8,
        )
        return {**result, "title": dl.title}
    finally:
        shutil.rmtree(work, ignore_errors=True)

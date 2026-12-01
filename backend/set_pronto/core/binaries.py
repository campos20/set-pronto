"""Locate bundled external tools (ffmpeg, ffprobe). Electron sets SET_PRONTO_BIN_DIR and PATH."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def bin_dir() -> Path | None:
    value = os.environ.get("SET_PRONTO_BIN_DIR")
    return Path(value) if value else None


def prepend_bin_dir_to_path() -> None:
    """Make libraries that call `ffmpeg` by name (audio-separator, pydub) use the bundled build."""
    d = bin_dir()
    if d and d.is_dir():
        parts = os.environ.get("PATH", "").split(os.pathsep)
        if str(d) not in parts:
            os.environ["PATH"] = os.pathsep.join([str(d), *parts])


def find_tool(name: str) -> str | None:
    exe = f"{name}.exe" if sys.platform == "win32" else name
    d = bin_dir()
    if d and (d / exe).is_file():
        return str(d / exe)
    return shutil.which(name)

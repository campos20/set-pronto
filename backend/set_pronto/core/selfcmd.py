"""Build a command line that re-invokes this backend (frozen binary or `python -m`)."""

from __future__ import annotations

import sys


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def self_command(*args: str) -> list[str]:
    if is_frozen():
        return [sys.executable, *args]
    return [sys.executable, "-m", "set_pronto.cli", *args]


def no_window_kwargs() -> dict:
    """Prevent child processes from flashing a console window on Windows."""
    if sys.platform == "win32":
        import subprocess

        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}

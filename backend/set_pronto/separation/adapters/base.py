"""Common adapter interface so new engines/models can be added without touching the UI or jobs."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

ProgressFn = Callable[[float], None]


class SeparatorAdapter(Protocol):
    def separate(self, audio_path: Path, out_dir: Path, progress: ProgressFn) -> dict[str, Path]:
        """Separate `audio_path` into stems written to `out_dir`. Returns {stem_name: path}."""
        ...

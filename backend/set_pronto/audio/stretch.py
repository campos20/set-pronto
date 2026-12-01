"""Pitch and tempo changes with the Rubber Band command-line tool (run as a separate process).

Rubber Band is GPL-2.0-or-later; the Python bindings (pylibrb) are GPL-2.0-only and cannot be
combined in-process with this GPL-3.0 app, hence the CLI. See docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import logging
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from ..core.binaries import find_tool
from ..core.errors import AppError
from ..core.selfcmd import no_window_kwargs

log = logging.getLogger(__name__)

# Part of every stretch cache key: bump when the engine or its settings change.
RUBBERBAND_VERSION = "4.0.0"
STRETCH_SETTINGS_VERSION = 1

Engine = Literal["fine", "fast"]

PITCH_LIMIT = 12.0
TEMPO_MIN, TEMPO_MAX = 0.5, 1.5

_PERCENT = re.compile(r"^\s*(\d{1,3})%\s*$")
_PASS = re.compile(r"^Pass (\d)\b")


def needs_stretch(semitones: float, tempo_ratio: float) -> bool:
    return abs(semitones) > 1e-6 or abs(tempo_ratio - 1.0) > 1e-6


def build_command(
    exe: str,
    src: Path,
    dest: Path,
    semitones: float,
    tempo_ratio: float,
    preserve_formants: bool,
    engine: Engine = "fine",
) -> list[str]:
    if not -PITCH_LIMIT <= semitones <= PITCH_LIMIT:
        raise AppError("pitch_out_of_range")
    if not TEMPO_MIN <= tempo_ratio <= TEMPO_MAX:
        raise AppError("tempo_out_of_range")
    cmd = [exe, "-3" if engine == "fine" else "-2", "--centre-focus"]
    if abs(tempo_ratio - 1.0) > 1e-6:
        cmd += ["-T", f"{tempo_ratio:.6f}"]
    if abs(semitones) > 1e-6:
        cmd += ["-p", f"{semitones:.4f}"]
        if preserve_formants:
            cmd.append("-F")
    return [*cmd, str(src), str(dest)]


class ProgressParser:
    """Rubber Band prints 'Pass 1: Studying...' then 0..100%, then pass 2 (\\r separated)."""

    def __init__(self, report: Callable[[float], None], passes: int = 2) -> None:
        self.report = report
        self.passes = passes
        self.current_pass = 1
        self.best = 0.0

    def feed(self, line: str) -> None:
        if m := _PASS.match(line.strip()):
            self.current_pass = int(m.group(1))
            return
        if m := _PERCENT.match(line):
            value = ((self.current_pass - 1) + int(m.group(1)) / 100) / self.passes
            if value > self.best:
                self.best = min(value, 1.0)
                self.report(self.best)


def stretch(
    src: Path,
    dest: Path,
    semitones: float,
    tempo_ratio: float,
    preserve_formants: bool = True,
    engine: Engine = "fine",
    progress: Callable[[float], None] | None = None,
) -> None:
    exe = find_tool("rubberband")
    if not exe:
        raise AppError("rubberband_missing")
    tmp = dest.with_name(dest.stem + ".tmp" + dest.suffix)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_command(exe, src, tmp, semitones, tempo_ratio, preserve_formants, engine)
    log.info("Stretching: %s", " ".join(cmd))
    parser = ProgressParser(progress or (lambda _: None))
    proc = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **no_window_kwargs()
    )
    assert proc.stderr is not None
    tail: list[str] = []
    buf = b""
    while chunk := proc.stderr.read(256):
        buf += chunk
        *lines, buf = re.split(rb"[\r\n]", buf)
        for raw in lines:
            line = raw.decode("utf-8", "replace")
            parser.feed(line)
            if line.strip() and not _PERCENT.match(line):
                tail = [*tail[-9:], line]
    code = proc.wait()
    if code != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        raise AppError("stretch_failed", f"exit {code}: {' | '.join(tail)}")
    tmp.replace(dest)
    if progress:
        progress(1.0)  # Rubber Band's last printed value is 99%

"""Line protocol between the scheduler and `run-job` subprocesses.

The runner writes one JSON object per line, prefixed with MARKER, on its original stdout. Library
output (prints, tqdm) is redirected to stderr so it can never corrupt the stream.

    {"event": "progress", "progress": 0.42, "eta_s": 31.0}
    {"event": "result", "result": {...}}
    {"event": "error", "error_code": "audio_unreadable", "message": "..."}
"""

from __future__ import annotations

import json
from typing import Any

MARKER = "@@set-pronto@@ "

HEAVY = "heavy"
LIGHT = "light"

JOB_CLASSES: dict[str, str] = {
    "import": LIGHT,
    "model_download": LIGHT,
    "separate": HEAVY,
    "render": HEAVY,
    "analyze": LIGHT,
    "export": LIGHT,
    "youtube_import": LIGHT,
    "update_downloader": LIGHT,
    "leadsheet": HEAVY,  # chord recognition (torch)
}
SLOTS = {HEAVY: 1, LIGHT: 2}

ACTIVE_STATUSES = ("queued", "running")


def encode(event: dict[str, Any]) -> str:
    return MARKER + json.dumps(event) + "\n"


def decode(line: str) -> dict[str, Any] | None:
    if not line.startswith(MARKER):
        return None
    try:
        data = json.loads(line[len(MARKER) :])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None

"""Compute-device detection: CUDA → Apple MPS → CPU.

`detect_device()` imports torch, which is slow (seconds). The API process never calls it directly:
it runs `set-pronto-backend device` in a subprocess and caches the result (see `probe_device`).
"""

from __future__ import annotations

import json
import logging
import platform
import subprocess
from typing import Literal, TypedDict

from .selfcmd import no_window_kwargs, self_command

log = logging.getLogger(__name__)

DeviceKind = Literal["cuda", "mps", "cpu"]


class DeviceInfo(TypedDict):
    device: DeviceKind
    name: str
    torch_version: str | None
    error: str | None


def detect_device() -> DeviceInfo:
    try:
        import torch
    except Exception as exc:  # pragma: no cover - depends on the environment
        return {
            "device": "cpu",
            "name": platform.processor() or "CPU",
            "torch_version": None,
            "error": f"torch unavailable: {exc}",
        }

    if torch.cuda.is_available():
        return {
            "device": "cuda",
            "name": torch.cuda.get_device_name(0),
            "torch_version": torch.__version__,
            "error": None,
        }
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        return {
            "device": "mps",
            "name": "Apple GPU",
            "torch_version": torch.__version__,
            "error": None,
        }
    return {
        "device": "cpu",
        "name": platform.processor() or platform.machine() or "CPU",
        "torch_version": torch.__version__,
        "error": None,
    }


def probe_device(timeout_s: float = 120) -> DeviceInfo:
    """Run device detection in a subprocess so torch never loads into the API process."""
    try:
        out = subprocess.run(
            self_command("device"),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=True,
            **no_window_kwargs(),
        ).stdout
        return json.loads(out.strip().splitlines()[-1])
    except Exception as exc:
        log.exception("Device probe failed")
        return {"device": "cpu", "name": "CPU", "torch_version": None, "error": str(exc)}

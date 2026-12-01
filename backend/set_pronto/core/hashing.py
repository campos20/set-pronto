from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

CHUNK = 1024 * 1024


def sha256_file(path: Path, progress: Callable[[float], None] | None = None) -> str:
    total = path.stat().st_size or 1
    digest = hashlib.sha256()
    done = 0
    with path.open("rb") as f:
        while block := f.read(CHUNK):
            digest.update(block)
            done += len(block)
            if progress:
                progress(done / total)
    return digest.hexdigest()


def cache_key(*parts: object) -> str:
    """Stable key for a processing stage: hash of its input key and parameters (order matters)."""
    text = "\x1f".join(str(p) for p in parts)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]

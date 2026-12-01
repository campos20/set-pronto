from __future__ import annotations

from ..core.hashing import cache_key
from ..separation.registry import ModelSpec


def stems_key(source_sha256: str, model: ModelSpec) -> str:
    """Cache key of a separation: the original file's hash + the model's identity."""
    return cache_key("separate", source_sha256, model.id, model.revision)

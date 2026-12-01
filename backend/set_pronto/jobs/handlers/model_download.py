"""Download a separation model (and the shared files it needs)."""

from __future__ import annotations

from typing import Any

from ...separation.registry import load_registry
from ...separation.store import ModelStore


def run(ctx) -> dict[str, Any]:
    registry = load_registry()
    model = registry.get(ctx.payload["model_id"])
    store = ModelStore(ctx.paths.models, registry)
    store.install(model, ctx.progress)
    ctx.conn.execute(
        """INSERT INTO installed_models (model_id, files_json, size_bytes) VALUES (?, ?, ?)
           ON CONFLICT (model_id) DO UPDATE SET installed_at = excluded.installed_at""",
        (model.id, str([f.name for f in model.files]), model.size),
    )
    return {"model_id": model.id}

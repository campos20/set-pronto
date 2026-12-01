"""Separate a song's original audio into instrumental + vocals (cached by source hash + model)."""

from __future__ import annotations

import shutil
from typing import Any

from ...core.errors import AppError
from ...library import audio
from ...library import repo as library_repo
from ...separation.adapters.audio_separator import AudioSeparatorAdapter
from ...separation.registry import load_registry
from ...separation.store import ModelStore
from ..stems import stems_key


def run(ctx) -> dict[str, Any]:
    registry = load_registry()
    model = registry.get(ctx.payload["model_id"])
    sha = ctx.payload["source_sha256"]

    cached = library_repo.get_separation(ctx.conn, sha, model.id, model.revision)
    if cached:
        return {"stems": cached, "cached": True}

    store = ModelStore(ctx.paths.models, registry)
    if not store.status(model).installed:
        raise AppError("model_not_installed", model.id)

    source = library_repo.get_source(ctx.conn, sha)
    # Always separate from the original, unprocessed file.
    source_path = ctx.paths.source_file(sha, source["ext"])
    if not source_path.is_file():
        raise AppError("file_not_found", str(source_path))

    key = stems_key(sha, model)
    final_dir = ctx.paths.stems_dir(key)
    work_dir = final_dir.with_name(key + ".tmp")
    shutil.rmtree(work_dir, ignore_errors=True)

    # M4A/AAC originals are decoded to WAV first: the separation engine cannot read them.
    separation_input = audio.libsndfile_input(
        source_path, ctx.paths.library / "decoded" / f"source-{sha}.wav"
    )
    ctx.progress(0.02)

    adapter = AudioSeparatorAdapter(
        model, ctx.paths.models, force_cpu=bool(ctx.payload.get("force_cpu"))
    )
    stems = adapter.separate(separation_input, work_dir, lambda f: ctx.progress(0.02 + 0.88 * f))

    for name, path in stems.items():
        audio.write_peaks(path, ctx.paths.peaks_file(f"stem-{key}-{name}"))
    ctx.progress(0.97)

    shutil.rmtree(final_dir, ignore_errors=True)
    work_dir.replace(final_dir)
    relative = {
        name: str((final_dir / path.name).relative_to(ctx.paths.library))
        for name, path in stems.items()
    }
    library_repo.save_separation(ctx.conn, sha, model.id, model.revision, relative)
    return {"stems": relative, "cached": False}

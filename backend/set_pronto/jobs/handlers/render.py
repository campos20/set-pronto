"""Render a song: pitch/tempo (Rubber Band) and then, for target 'final', the edit list.

Works from the settings snapshot in the payload, so changing a song while it renders never mixes
settings. Every stage is cached under its key (library/pipeline.py).
"""

from __future__ import annotations

from typing import Any

from ...audio import stretch as rb
from ...audio.edits import apply_edits
from ...core.errors import AppError
from ...library import audio, pipeline
from ...separation.registry import load_registry


def _processing_input(ctx, plan: pipeline.Plan):
    """The base audio as a WAV Rubber Band / numpy can read (decodes compressed originals once)."""
    assert plan.base_path is not None
    if plan.base_path.suffix.lower() == ".wav":
        return plan.base_path
    decoded = ctx.paths.library / "decoded" / f"{plan.base_key}.wav"
    if not decoded.is_file():
        audio.decode_to_wav(plan.base_path, decoded)
    return decoded


def run(ctx) -> dict[str, Any]:
    target = ctx.payload["target"]
    settings = pipeline.Settings(**ctx.payload["settings"])
    plan = pipeline.make_plan(ctx.paths, load_registry(), ctx.conn, settings)
    if plan.needs_separation:
        raise AppError("separation_required")
    song_id = ctx.payload["song_id"]
    stretch_share = 0.85 if target == "stretched" else 0.7

    if plan.needs_stretch and not pipeline.stretched_ready(plan):
        src = _processing_input(ctx, plan)
        ctx.progress(0.05)
        assert plan.stretched_path is not None
        rb.stretch(
            src,
            plan.stretched_path,
            settings.pitch_semitones,
            settings.tempo_ratio,
            settings.preserve_formants,
            engine="fine",
            progress=lambda f: ctx.progress(0.05 + stretch_share * f),
        )
        audio.write_peaks(plan.stretched_path, ctx.paths.peaks_file(plan.stretched_peaks))
        pipeline.record_render(
            ctx.conn,
            plan.stretched_key,
            song_id,
            "stretched",
            plan.stretched_path,
            ctx.paths.library,
            {
                "pitch": settings.pitch_semitones,
                "tempo": settings.tempo_ratio,
                "formants": settings.preserve_formants,
            },
        )
    ctx.progress(0.9 if target == "stretched" else 0.75)
    if target == "stretched":
        return {"key": plan.stretched_key}

    if not pipeline.final_ready(plan):
        src = plan.stretched_path if plan.needs_stretch else _processing_input(ctx, plan)
        assert src is not None
        data, sr = audio.read_audio(src)
        rendered = apply_edits(data, sr, settings.edits, settings.tempo_ratio)
        if rendered.shape[0] == 0:
            raise AppError("edits_empty")
        audio.write_wav(plan.final_path, rendered, sr)
        audio.write_peaks(plan.final_path, ctx.paths.peaks_file(plan.final_peaks))
        pipeline.record_render(
            ctx.conn,
            plan.final_key,
            song_id,
            "song",
            plan.final_path,
            ctx.paths.library,
            {"stretched": plan.stretched_key, "edits": settings.edits.canonical()},
        )
    ctx.progress(1.0)
    return {"key": plan.final_key}

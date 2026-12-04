"""Render a song: pitch/tempo (Rubber Band), then for 'final' the edit list, then for 'normalized'
the loudness normalization (always last, since every earlier step changes loudness).

Works from the settings snapshot in the payload, so changing a song while it renders never mixes
settings. Every stage is cached under its key (library/pipeline.py).

Stems mode: each stem is stretched on its own, the song's stretched mix (stems at their volumes) is
what the editor uses, and 'normalized' writes every stem with the gain curve computed on the mix.
"""

from __future__ import annotations

import math
import shutil
from typing import Any

import numpy as np

from ...audio import loudness
from ...audio import stretch as rb
from ...audio.edits import apply_edits
from ...audio.mix import mix_files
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


def _stretch_params(settings: pipeline.Settings) -> dict[str, Any]:
    return {
        "pitch": settings.pitch_semitones,
        "tempo": settings.tempo_ratio,
        "formants": settings.preserve_formants,
    }


def _stretch_song(ctx, plan: pipeline.Plan, song_id: str, start: float, share: float) -> None:
    settings = plan.settings
    src = _processing_input(ctx, plan)
    ctx.progress(start)
    assert plan.stretched_path is not None
    rb.stretch(
        src,
        plan.stretched_path,
        settings.pitch_semitones,
        settings.tempo_ratio,
        settings.preserve_formants,
        engine="fine",
        progress=lambda f: ctx.progress(start + share * f),
    )
    audio.write_peaks(plan.stretched_path, ctx.paths.peaks_file(plan.stretched_peaks))
    pipeline.record_render(
        ctx.conn,
        plan.stretched_key,
        song_id,
        "stretched",
        plan.stretched_path,
        ctx.paths.library,
        _stretch_params(settings),
    )


def _stretch_stems(ctx, plan: pipeline.Plan, song_id: str, start: float, share: float) -> None:
    """Stems mode: pitch/tempo on every stem (muted ones too: the show mixer can bring them back),
    then the song's mix of them at the current volumes."""
    settings = plan.settings
    todo = [
        s
        for s in plan.stems
        if plan.needs_stretch and s.stretched_path and not s.stretched_path.is_file()
    ]
    for i, stem in enumerate(todo):
        assert stem.base_path is not None and stem.stretched_path is not None
        base = start + share * i / len(todo)
        rb.stretch(
            stem.base_path,
            stem.stretched_path,
            settings.pitch_semitones,
            settings.tempo_ratio,
            settings.preserve_formants,
            engine="fine",
            progress=lambda f, base=base: ctx.progress(base + share * f / len(todo)),
        )
        pipeline.record_render(
            ctx.conn,
            stem.stretched_key,
            song_id,
            "stretched",
            stem.stretched_path,
            ctx.paths.library,
            {**_stretch_params(settings), "stem": stem.name},
        )
    if not pipeline.stretched_ready(plan):
        assert plan.stretched_path is not None
        inputs = [(s.stretched_path, s.volume) for s in plan.stems]
        mix_files(inputs, plan.stretched_path)  # type: ignore[arg-type]
        audio.write_peaks(plan.stretched_path, ctx.paths.peaks_file(plan.stretched_peaks))


def _final_stem(ctx, plan: pipeline.Plan, stem: pipeline.StemPlan, song_id: str) -> None:
    settings = plan.settings
    assert stem.stretched_path is not None
    data, sr = audio.read_audio(stem.stretched_path)
    rendered = apply_edits(data, sr, settings.edits, settings.tempo_ratio)
    if rendered.shape[0] == 0:
        raise AppError("edits_empty")
    audio.write_wav(stem.final_path, rendered, sr)
    pipeline.record_render(
        ctx.conn,
        stem.final_key,
        song_id,
        "song",
        stem.final_path,
        ctx.paths.library,
        {"stretched": stem.stretched_key, "edits": settings.edits.canonical(), "stem": stem.name},
    )


def _normalize_stems(ctx, plan: pipeline.Plan, song_id: str, goal, key: str, dest) -> Any:
    """Gain computed on the mix of the stems' finals, the same curve applied to every stem. Stems
    are written first and the mix last, so an existing mix means every stem is there."""
    for stem in plan.stems:
        if not stem.final_path.is_file():
            _final_stem(ctx, plan, stem, song_id)
    ctx.progress(0.85)
    mix: np.ndarray | None = None
    sr = 44100
    for stem in plan.stems:
        data, sr = audio.read_audio(stem.final_path)
        if mix is None:
            mix = np.zeros_like(data)
        n = min(mix.shape[0], data.shape[0])
        if stem.volume > 0:
            mix[:n] += stem.volume * data[:n]
        del data
    assert mix is not None
    result = loudness.normalize(mix, sr, goal.lufs, goal.true_peak_db)
    del mix
    stems_dir = pipeline.normalized_stems_dir(ctx.paths, key)
    work = stems_dir.with_name(stems_dir.name + ".tmp")
    shutil.rmtree(work, ignore_errors=True)
    for stem in plan.stems:
        data, sr = audio.read_audio(stem.final_path)
        curve = result.curve
        if data.shape[0] != curve.shape[0]:  # stems agree to the sample in practice; be safe
            curve = np.resize(curve, data.shape[0])
        audio.write_wav(work / f"{stem.name}.wav", loudness.apply_gain_curve(data, curve), sr)
        del data
    shutil.rmtree(stems_dir, ignore_errors=True)
    work.replace(stems_dir)
    audio.write_wav(dest, result.audio, sr)
    return result


def run(ctx) -> dict[str, Any]:
    target = ctx.payload["target"]
    settings = pipeline.Settings(**ctx.payload["settings"])
    plan = pipeline.make_plan(ctx.paths, load_registry(), ctx.conn, settings)
    if plan.needs_separation:
        raise AppError("separation_required")
    song_id = ctx.payload["song_id"]
    stretch_share = {"stretched": 0.85, "final": 0.7, "normalized": 0.55}[target]

    if plan.is_stems:
        _stretch_stems(ctx, plan, song_id, 0.05, stretch_share)
    elif plan.needs_stretch and not pipeline.stretched_ready(plan):
        _stretch_song(ctx, plan, song_id, 0.05, stretch_share)
    ctx.progress(0.9 if target == "stretched" else 0.75)
    if target == "stretched":
        return {"key": plan.stretched_key}

    if not pipeline.final_ready(plan):
        if plan.needs_stretch or plan.is_stems:
            src = plan.stretched_path
        else:
            src = _processing_input(ctx, plan)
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
    if target == "final":
        ctx.progress(1.0)
        return {"key": plan.final_key}

    goal = pipeline.LoudnessTarget(ctx.payload["target_lufs"], ctx.payload["target_tp"])
    key = pipeline.normalized_key(plan, goal)
    dest = pipeline.normalized_path(ctx.paths, key)
    if not dest.is_file():
        ctx.progress(0.8)
        if plan.is_stems:
            result = _normalize_stems(ctx, plan, song_id, goal, key, dest)
        else:
            data, sr = audio.read_audio(plan.final_path)
            result = loudness.normalize(data, sr, goal.lufs, goal.true_peak_db)
            del data
            audio.write_wav(dest, result.audio, sr)

        def finite(x: float) -> float | None:
            return round(x, 2) if math.isfinite(x) else None

        pipeline.record_render(
            ctx.conn,
            key,
            song_id,
            "normalized",
            dest,
            ctx.paths.library,
            {"final": plan.final_key, "lufs": goal.lufs, "tp": goal.true_peak_db},
            loudness={
                "lufs_before": finite(result.lufs_before),
                "tp_before": finite(result.true_peak_before),
                "lufs_after": finite(result.lufs_after),
                "tp_after": finite(result.true_peak_after),
                "gain_db": round(result.gain_db, 2),
            },
        )
    ctx.progress(1.0)
    return {"key": key}

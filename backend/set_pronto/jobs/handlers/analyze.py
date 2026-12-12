"""What the app finds out about a song by itself, from the original audio: beats and tempo (snapping
in the editor), key and tuning (song information). Each one is cached on its own."""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from ...library import audio
from ...library import repo as library_repo

SAMPLE_RATE = 22050
KEY_VERSION = 1


def beats_file(ctx_paths, sha: str):
    return ctx_paths.peaks_file(f"beats-{sha}")


def key_file(ctx_paths, sha: str):
    return ctx_paths.peaks_file(f"key-{sha}-v{KEY_VERSION}")


def decode_mono_at(path, sample_rate: int) -> np.ndarray:
    """Mono samples at exactly `sample_rate` (decode_mono keeps a WAV/FLAC/MP3's own rate)."""
    import librosa

    samples, sr = audio.decode_mono(path, sample_rate)
    if sr != sample_rate:
        samples = librosa.resample(samples, orig_sr=sr, target_sr=sample_rate)
    return samples


def detect_beats(ctx, sha: str, samples: np.ndarray) -> dict[str, Any]:
    """Beats of a source (mono, at SAMPLE_RATE), cached in the peaks folder; stores the BPM."""
    import librosa

    dest = beats_file(ctx.paths, sha)
    if dest.is_file():
        return json.loads(dest.read_text("utf-8"))
    tempo, beats = librosa.beat.beat_track(y=samples, sr=SAMPLE_RATE, units="time")
    bpm = float(np.atleast_1d(tempo)[0]) if np.size(tempo) else 0.0
    result = {
        "bpm": round(bpm, 2) if bpm > 0 else None,
        "beats": [round(float(t), 4) for t in beats],
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result), encoding="utf-8")
    ctx.conn.execute("UPDATE songs SET bpm = ? WHERE source_sha256 = ?", (result["bpm"], sha))
    return result


def detect_key(ctx, sha: str, samples: np.ndarray) -> dict[str, Any]:
    from ...audio import key as keys

    dest = key_file(ctx.paths, sha)
    if dest.is_file():
        return json.loads(dest.read_text("utf-8"))
    key, tuning = keys.analyze(samples, SAMPLE_RATE)
    result = {
        "key": {"tonic": key.tonic, "mode": key.mode} if key else None,
        "tuning_cents": tuning,
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    tmp.replace(dest)
    return result


def run(ctx) -> dict[str, Any]:
    sha = ctx.payload["source_sha256"]
    if beats_file(ctx.paths, sha).is_file() and key_file(ctx.paths, sha).is_file():
        return {"cached": True}
    source = library_repo.get_source(ctx.conn, sha)
    samples = decode_mono_at(ctx.paths.source_file(sha, source["ext"]), SAMPLE_RATE)
    ctx.progress(0.3)
    result = detect_beats(ctx, sha, samples)
    ctx.progress(0.8)
    detect_key(ctx, sha, samples)
    ctx.progress(1.0)
    return {"bpm": result["bpm"], "beats": len(result["beats"])}

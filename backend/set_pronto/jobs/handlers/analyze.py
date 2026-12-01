"""Beat and tempo detection (librosa) on the original audio, for snapping in the editor."""

from __future__ import annotations

import json
from typing import Any

from ...library import audio
from ...library import repo as library_repo

SAMPLE_RATE = 22050


def beats_file(ctx_paths, sha: str):
    return ctx_paths.peaks_file(f"beats-{sha}")


def run(ctx) -> dict[str, Any]:
    import librosa
    import numpy as np

    sha = ctx.payload["source_sha256"]
    dest = beats_file(ctx.paths, sha)
    if dest.is_file():
        return json.loads(dest.read_text("utf-8")) | {"cached": True}
    source = library_repo.get_source(ctx.conn, sha)
    samples, sr = audio.decode_mono(ctx.paths.source_file(sha, source["ext"]), SAMPLE_RATE)
    ctx.progress(0.3)
    tempo, beats = librosa.beat.beat_track(y=samples, sr=sr, units="time")
    bpm = float(np.atleast_1d(tempo)[0]) if np.size(tempo) else 0.0
    result = {
        "bpm": round(bpm, 2) if bpm > 0 else None,
        "beats": [round(float(t), 4) for t in beats],
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result), encoding="utf-8")
    ctx.conn.execute("UPDATE songs SET bpm = ? WHERE source_sha256 = ?", (result["bpm"], sha))
    ctx.progress(1.0)
    return {"bpm": result["bpm"], "beats": len(result["beats"])}

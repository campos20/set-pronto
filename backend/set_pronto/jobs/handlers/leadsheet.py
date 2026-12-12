"""Write a lead sheet (MusicXML) for a song: beats, chords, key and sections of the original audio.

The analysis (beats + chord segments) depends only on the source and the chord model, so it is
cached (`peaks/chords-<sha>-<model revision>.json`); the sheet itself is rebuilt from it with the
song's current key, tempo and edits every time, which takes a moment.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ...audio.edits import parse_edits
from ...core.errors import AppError
from ...library import repo as library_repo
from ...separation.registry import ModelSpec, load_registry
from ...separation.store import ModelStore
from . import analyze

ANALYSIS_VERSION = 1


def analysis_file(paths, sha: str, model: ModelSpec) -> Path:
    return paths.peaks_file(f"chords-{sha}-{model.revision}-v{ANALYSIS_VERSION}")


def analyze_chords(ctx, sha: str, model: ModelSpec) -> dict[str, Any]:
    from ...leadsheet import chordnet

    dest = analysis_file(ctx.paths, sha, model)
    if dest.is_file():
        return json.loads(dest.read_text("utf-8"))
    store = ModelStore(ctx.paths.models, load_registry())
    if not store.status(model).installed:
        raise AppError("model_not_installed", model.id)
    source = library_repo.get_source(ctx.conn, sha)
    assert chordnet.SAMPLE_RATE == analyze.SAMPLE_RATE  # one decode serves beats and chords
    samples = analyze.decode_mono_at(ctx.paths.source_file(sha, source["ext"]), analyze.SAMPLE_RATE)
    ctx.progress(0.05)
    beats = analyze.detect_beats(ctx, sha, samples)["beats"]
    ctx.progress(0.15)
    checkpoints = [ctx.paths.models / f.name for f in model.files]
    segments = chordnet.recognize(
        samples, checkpoints, beat_times=beats, progress=lambda f: ctx.progress(0.15 + 0.8 * f)
    )
    result = {
        "beats": beats,
        "segments": [[round(s, 3), round(e, 3), label] for s, e, label in segments],
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    tmp.replace(dest)
    return result


def write_text_atomic(dest: Path, text: str) -> None:
    if not dest.parent.is_dir():
        raise AppError("leadsheet_destination_missing", str(dest.parent))
    tmp = dest.with_name(f".{dest.name}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, dest)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise AppError("leadsheet_write_failed", str(exc)) from exc


def run(ctx) -> dict[str, Any]:
    from ...leadsheet import musicxml, sheet

    p = ctx.payload
    model = load_registry().get(p["model_id"])
    analysis = analyze_chords(ctx, p["source_sha256"], model)
    ctx.progress(0.96)

    settings = p["settings"]
    duration = float(p.get("duration_s") or 0) or None
    edits = parse_edits(settings.get("edits_json"))
    kept = (
        [(s.src_start, s.src_end) for s in edits.resolved(duration)]
        if edits.segments and duration
        else None
    )
    key = p.get("key")  # corrected by the user
    lead = sheet.build(
        title=p["title"],
        artist=p.get("artist"),
        beats=analysis["beats"],
        segments=[tuple(s) for s in analysis["segments"]],
        pitch_semitones=float(settings.get("pitch_semitones", 0)),
        tempo_ratio=float(settings.get("tempo_ratio", 1)),
        kept=kept,
        time_signature=p.get("time_signature", "auto"),
        key=(key["tonic"], key["mode"]) if key else None,
    )
    if not lead.measures:
        raise AppError("leadsheet_no_chords")
    dest = Path(p["dest_path"])
    write_text_atomic(dest, musicxml.to_musicxml(lead))
    ctx.progress(1.0)
    return {
        "path": str(dest),
        "bars": len(lead.measures),
        "key": sheet.key_name(lead.fifths, lead.mode),
        "time_signature": lead.meter.name,
    }

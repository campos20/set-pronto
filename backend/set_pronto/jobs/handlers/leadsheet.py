"""Write a lead sheet (MusicXML) for a song: beats, chords, key and sections of the original audio.

The analysis (beats + chord segments) depends only on the source and the chord model, so it is
cached (`peaks/chords-<sha>-<model revision>.json`); the sheet itself is rebuilt from it with the
song's current key, tempo and edits every time, which takes a moment.

Notes are transcribed only for the bars the musician marked as solos, region by region, from the
chosen audio (the mix or a separated stem). Each region is cached on its own
(`peaks/notes-<key>.json`), so marking one more solo transcribes just that one.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ...audio.edits import parse_edits
from ...core.errors import AppError
from ...core.hashing import cache_key
from ...library import repo as library_repo
from ...separation.registry import ModelSpec, load_registry
from ...separation.store import ModelStore
from . import analyze

ANALYSIS_VERSION = 1
NOTES_VERSION = 1
REGION_PADDING_S = 0.5  # context around a region, so its first and last notes are heard whole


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


def notes_file(paths, sha: str, audio_id: str, model: ModelSpec, start: float, end: float) -> Path:
    """Named after the source (so cleanup finds it) plus a key of what was transcribed."""
    key = cache_key(audio_id, model.id, model.revision, f"{start:.3f}", f"{end:.3f}", NOTES_VERSION)
    return paths.peaks_file(f"notes-{sha}-{key}")


def transcribe_solos(
    ctx, sha: str, solos: dict[str, Any], progress
) -> list[tuple[float, float, int, float]]:
    """Notes (source time) inside every marked region, from cache where possible."""
    from ...leadsheet import basicpitch

    model = load_registry().get(solos["model_id"])
    regions = [(float(s), float(e)) for s, e in solos["regions"]]
    files = [notes_file(ctx.paths, sha, solos["audio_id"], model, s, e) for s, e in regions]
    notes: list[tuple[float, float, int, float]] = []
    samples = None
    for i, ((start, end), dest) in enumerate(zip(regions, files, strict=True)):
        if dest.is_file():
            found = [tuple(n) for n in json.loads(dest.read_text("utf-8"))]
        else:
            if samples is None:
                store = ModelStore(ctx.paths.models, load_registry())
                if not store.status(model).installed:
                    raise AppError("model_not_installed", model.id)
                audio = Path(solos["audio_path"])
                if not audio.is_file():
                    raise AppError("leadsheet_stem_missing", solos["stem"])
                samples = analyze.decode_mono_at(audio, basicpitch.SAMPLE_RATE)
            offset = max(0.0, start - REGION_PADDING_S)
            a = int(offset * basicpitch.SAMPLE_RATE)
            b = int((end + REGION_PADDING_S) * basicpitch.SAMPLE_RATE)
            raw = basicpitch.transcribe(
                samples[a:b],
                ctx.paths.models / model.files[0].name,
                progress=lambda f, i=i: progress((i + f) / len(regions)),
            )
            found = [
                (round(s + offset, 3), round(e + offset, 3), int(p), round(float(amp), 3))
                for s, e, p, amp in raw
                if start <= s + offset < end
            ]
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".tmp")
            tmp.write_text(json.dumps(found), encoding="utf-8")
            tmp.replace(dest)
        notes.extend(found)
        progress((i + 1) / len(regions))
    return notes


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
    solos = p.get("solos")
    chord_share = 0.6 if solos else 0.96
    analysis = analyze_chords(ctx, p["source_sha256"], model)
    ctx.progress(chord_share)
    notes = (
        transcribe_solos(
            ctx,
            p["source_sha256"],
            solos,
            lambda f: ctx.progress(chord_share + (0.96 - chord_share) * f),
        )
        if solos
        else []
    )

    settings = p["settings"]
    duration = float(p.get("duration_s") or 0) or None
    edits = parse_edits(settings.get("edits_json"))
    kept = (
        [(s.src_start, s.src_end) for s in edits.resolved(duration)]
        if edits.segments and duration
        else None
    )
    lead = sheet.build(
        title=p["title"],
        artist=p.get("artist"),
        beats=analysis["beats"],
        segments=[tuple(s) for s in analysis["segments"]],
        pitch_semitones=float(settings.get("pitch_semitones", 0)),
        tempo_ratio=float(settings.get("tempo_ratio", 1)),
        kept=kept,
        solo_regions=[tuple(r) for r in solos["regions"]] if solos else (),
        notes=notes,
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
    }

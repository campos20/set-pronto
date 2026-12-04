"""Where each processing stage of a song lives, keyed by exactly what produced it.

    base       original source file, or the separated stem (instrumental) for vocal-removal modes
    stretched  base after pitch/tempo (same as base when both are unchanged)
    final      stretched after the edit list
    normalized final at a loudness target (per target, so setlists with the same target share it)

Every key is a hash of the previous key plus this stage's parameters (docs/ARCHITECTURE.md §2), so
changing tempo reuses the separation, and changing an edit reuses the stretched audio.

Stems mode: every stem goes through stretched and final on its own (keys independent of the stem
volumes). `base` and `stretched` of the song are then mixes of the stems at the song's volumes
(what the editor, previews and waveform use), so `final` and `normalized` depend on the volumes.
`normalized` also writes one file per stem with the gain curve of the mix (they sum to the mix).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..audio.edits import EDITS_VERSION, EditList, parse_edits
from ..audio.loudness import NORMALIZE_VERSION
from ..audio.stretch import RUBBERBAND_VERSION, STRETCH_SETTINGS_VERSION, needs_stretch
from ..core.hashing import cache_key
from ..core.paths import AppPaths
from ..jobs.stems import stems_key
from ..separation.registry import ModelSpec, Registry
from . import repo as library_repo

MAX_STEM_VOLUME = 2.0


def parse_volumes(text: str | None) -> dict[str, float]:
    try:
        raw = json.loads(text or "{}")
    except ValueError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(k): min(MAX_STEM_VOLUME, max(0.0, float(v)))
        for k, v in raw.items()
        if isinstance(v, int | float)
    }


def stem_volumes(model: ModelSpec | None, text: str | None) -> dict[str, float]:
    """Volume of every stem of a stems model (1.0 when never set). Empty for other modes."""
    if model is None or model.mode != "stems":
        return {}
    saved = parse_volumes(text)
    return {name: round(saved.get(name, 1.0), 3) for name in model.stems}


@dataclass(frozen=True)
class Settings:
    """Snapshot of the song settings a render is made from (stored in render job payloads)."""

    source_sha256: str
    source_ext: str
    separation_mode: str
    quality: str
    pitch_semitones: float
    tempo_ratio: float
    preserve_formants: bool
    edits_json: str
    # Default: render jobs queued by an older version carry no volumes.
    stem_volumes_json: str = "{}"

    @classmethod
    def from_song(cls, song: Any) -> Settings:
        return cls(
            source_sha256=song["source_sha256"],
            source_ext=song["ext"],
            separation_mode=song["separation_mode"],
            quality=song["quality"],
            pitch_semitones=float(song["pitch_semitones"]),
            tempo_ratio=float(song["tempo_ratio"]),
            preserve_formants=bool(song["preserve_formants"]),
            edits_json=parse_edits(song["edits_json"]).model_dump_json(),
            stem_volumes_json=json.dumps(parse_volumes(song["stem_volumes_json"]), sort_keys=True),
        )

    def to_payload(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def edits(self) -> EditList:
        return parse_edits(self.edits_json)


@dataclass(frozen=True)
class StemPlan:
    """One stem of a stems-mode song through stretched and final (volume applied when mixing)."""

    name: str
    volume: float
    base_key: str
    base_path: Path | None  # None: separation not done yet
    stretched_key: str
    stretched_path: Path | None
    final_key: str
    final_path: Path


@dataclass(frozen=True)
class Plan:
    settings: Settings
    model_id: str | None
    base_key: str
    base_path: Path | None  # None: separation not done yet
    base_peaks: str
    stretched_key: str
    stretched_path: Path | None
    stretched_peaks: str
    needs_stretch: bool
    final_key: str
    final_path: Path
    final_peaks: str
    stems: tuple[StemPlan, ...] = ()  # stems mode only

    @property
    def needs_separation(self) -> bool:
        return self.base_path is None

    @property
    def is_stems(self) -> bool:
        return bool(self.stems)

    def stem(self, name: str) -> StemPlan | None:
        return next((s for s in self.stems if s.name == name), None)


def _stretched_key(base_key: str, s: Settings) -> str:
    return cache_key(
        "stretch",
        base_key,
        round(s.pitch_semitones, 4),
        round(s.tempo_ratio, 6),
        s.preserve_formants,
        RUBBERBAND_VERSION,
        STRETCH_SETTINGS_VERSION,
    )


def _final_key(stretched_key: str, s: Settings) -> str:
    return cache_key(
        "final", stretched_key, s.edits.canonical(), round(s.tempo_ratio, 6), EDITS_VERSION
    )


def _stem_plans(
    paths: AppPaths, model: ModelSpec, stems: dict[str, str] | None, s: Settings, stretch: bool
) -> tuple[StemPlan, ...]:
    key = stems_key(s.source_sha256, model)
    volumes = stem_volumes(model, s.stem_volumes_json)
    out = []
    for name in model.stems:
        base_key = cache_key("stem", key, name)
        base_path = paths.library / stems[name] if stems and name in stems else None
        if stretch:
            stretched_key = _stretched_key(base_key, s)
            stretched_path: Path | None = (
                paths.library / "renders" / "stretched" / (f"{stretched_key}.wav")
            )
        else:
            stretched_key, stretched_path = base_key, base_path
        final_key = _final_key(stretched_key, s)
        out.append(
            StemPlan(
                name=name,
                volume=volumes[name],
                base_key=base_key,
                base_path=base_path,
                stretched_key=stretched_key,
                stretched_path=stretched_path,
                final_key=final_key,
                final_path=paths.library / "renders" / "final" / f"{final_key}.wav",
            )
        )
    return tuple(out)


def _mix_key(stage: str, stems: tuple[StemPlan, ...], key_of) -> str:
    return cache_key("stemmix", stage, *[(p.name, key_of(p), p.volume) for p in stems])


def stemmix_path(paths: AppPaths, key: str) -> Path:
    return paths.library / "renders" / "stemmix" / f"{key}.wav"


def make_plan(paths: AppPaths, registry: Registry, conn: Any, settings: Settings) -> Plan:
    s = settings
    model = registry.model_for(s.separation_mode, s.quality)  # type: ignore[arg-type]
    stretch = needs_stretch(s.pitch_semitones, s.tempo_ratio)
    stem_plans: tuple[StemPlan, ...] = ()
    if model is None:
        base_key = cache_key("source", s.source_sha256)
        base_path: Path | None = paths.source_file(s.source_sha256, s.source_ext)
        base_peaks = f"source-{s.source_sha256}"
    elif model.mode == "stems":
        stems = library_repo.get_separation(conn, s.source_sha256, model.id, model.revision)
        stem_plans = _stem_plans(paths, model, stems, s, stretch)
        base_key = _mix_key("base", stem_plans, lambda p: p.base_key)
        base_path = stemmix_path(paths, base_key) if stems else None
        base_peaks = f"stemmix-{base_key}"
    else:
        key = stems_key(s.source_sha256, model)
        stems = library_repo.get_separation(conn, s.source_sha256, model.id, model.revision)
        base_key = cache_key("stem", key, "instrumental")
        base_path = paths.library / stems["instrumental"] if stems else None
        base_peaks = f"stem-{key}-instrumental"

    if stretch and stem_plans:
        stretched_key = _mix_key("stretched", stem_plans, lambda p: p.stretched_key)
        stretched_path: Path | None = (
            stemmix_path(paths, stretched_key) if base_path is not None else None
        )
        stretched_peaks = f"stemmix-{stretched_key}"
    elif stretch:
        stretched_key = _stretched_key(base_key, s)
        stretched_path = paths.library / "renders" / "stretched" / f"{stretched_key}.wav"
        stretched_peaks = f"stretched-{stretched_key}"
    else:
        stretched_key, stretched_path, stretched_peaks = base_key, base_path, base_peaks

    final_key = _final_key(stretched_key, s)
    return Plan(
        settings=s,
        model_id=model.id if model else None,
        base_key=base_key,
        base_path=base_path,
        base_peaks=base_peaks,
        stretched_key=stretched_key,
        stretched_path=stretched_path,
        stretched_peaks=stretched_peaks,
        needs_stretch=stretch,
        final_key=final_key,
        final_path=paths.library / "renders" / "final" / f"{final_key}.wav",
        final_peaks=f"final-{final_key}",
        stems=stem_plans,
    )


@dataclass(frozen=True)
class LoudnessTarget:
    lufs: float
    true_peak_db: float


def normalized_key(plan: Plan, target: LoudnessTarget) -> str:
    return cache_key(
        "normalized",
        plan.final_key,
        round(target.lufs, 2),
        round(target.true_peak_db, 2),
        NORMALIZE_VERSION,
    )


def normalized_path(paths: AppPaths, key: str) -> Path:
    return paths.library / "renders" / "normalized" / f"{key}.wav"


def normalized_stems_dir(paths: AppPaths, key: str) -> Path:
    """Stems mode: one file per stem next to the normalized mix (written before the mix)."""
    return paths.library / "renders" / "normalized" / key


def normalized_stem_path(paths: AppPaths, key: str, stem: str) -> Path:
    return normalized_stems_dir(paths, key) / f"{stem}.wav"


def stems_stretched_ready(plan: Plan) -> bool:
    """Stems mode: every stem has its pitch/tempo applied (the song's mix is then quick to make)."""
    return bool(plan.stems) and all(
        p.stretched_path is not None and p.stretched_path.is_file() for p in plan.stems
    )


def stretched_ready(plan: Plan) -> bool:
    return plan.stretched_path is not None and plan.stretched_path.is_file()


def final_ready(plan: Plan) -> bool:
    return plan.final_path.is_file()


def record_render(
    conn: Any,
    key: str,
    song_id: str,
    kind: str,
    path: Path,
    library: Path,
    params: dict,
    loudness: dict | None = None,
) -> None:
    lo = loudness or {}
    conn.execute(
        """INSERT INTO renders (cache_key, song_id, kind, path, params_json,
                                lufs_before, tp_before, lufs_after, tp_after, gain_db)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (cache_key) DO UPDATE SET
             last_used_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')""",
        (
            key,
            song_id,
            kind,
            str(path.relative_to(library)),
            json.dumps(params),
            lo.get("lufs_before"),
            lo.get("tp_before"),
            lo.get("lufs_after"),
            lo.get("tp_after"),
            lo.get("gain_db"),
        ),
    )


def loudness_of(conn: Any, key: str) -> dict | None:
    row = conn.execute(
        "SELECT lufs_before, tp_before, lufs_after, tp_after, gain_db FROM renders "
        "WHERE cache_key = ?",
        (key,),
    ).fetchone()
    return dict(row) if row else None

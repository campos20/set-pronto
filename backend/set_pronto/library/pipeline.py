"""Where each processing stage of a song lives, keyed by exactly what produced it.

    base       original source file, or the separated stem (instrumental) for vocal-removal modes
    stretched  base after pitch/tempo (same as base when both are unchanged)
    final      stretched after the edit list

Every key is a hash of the previous key plus this stage's parameters (docs/ARCHITECTURE.md §2), so
changing tempo reuses the separation, and changing an edit reuses the stretched audio.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..audio.edits import EDITS_VERSION, EditList, parse_edits
from ..audio.stretch import RUBBERBAND_VERSION, STRETCH_SETTINGS_VERSION, needs_stretch
from ..core.hashing import cache_key
from ..core.paths import AppPaths
from ..jobs.stems import stems_key
from ..separation.registry import Registry
from . import repo as library_repo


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
        )

    def to_payload(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def edits(self) -> EditList:
        return parse_edits(self.edits_json)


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

    @property
    def needs_separation(self) -> bool:
        return self.base_path is None


def make_plan(paths: AppPaths, registry: Registry, conn: Any, settings: Settings) -> Plan:
    s = settings
    model = registry.model_for(s.separation_mode, s.quality)  # type: ignore[arg-type]
    if model is None:
        base_key = cache_key("source", s.source_sha256)
        base_path: Path | None = paths.source_file(s.source_sha256, s.source_ext)
        base_peaks = f"source-{s.source_sha256}"
    else:
        key = stems_key(s.source_sha256, model)
        stems = library_repo.get_separation(conn, s.source_sha256, model.id, model.revision)
        base_key = cache_key("stem", key, "instrumental")
        base_path = paths.library / stems["instrumental"] if stems else None
        base_peaks = f"stem-{key}-instrumental"

    stretch = needs_stretch(s.pitch_semitones, s.tempo_ratio)
    if stretch:
        stretched_key = cache_key(
            "stretch",
            base_key,
            round(s.pitch_semitones, 4),
            round(s.tempo_ratio, 6),
            s.preserve_formants,
            RUBBERBAND_VERSION,
            STRETCH_SETTINGS_VERSION,
        )
        stretched_path = paths.library / "renders" / "stretched" / f"{stretched_key}.wav"
        stretched_peaks = f"stretched-{stretched_key}"
    else:
        stretched_key, stretched_path, stretched_peaks = base_key, base_path, base_peaks

    final_key = cache_key(
        "final", stretched_key, s.edits.canonical(), round(s.tempo_ratio, 6), EDITS_VERSION
    )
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
    )


def stretched_ready(plan: Plan) -> bool:
    return plan.stretched_path is not None and plan.stretched_path.is_file()


def final_ready(plan: Plan) -> bool:
    return plan.final_path.is_file()


def record_render(
    conn: Any, key: str, song_id: str, kind: str, path: Path, library: Path, params: dict
) -> None:
    conn.execute(
        """INSERT INTO renders (cache_key, song_id, kind, path, params_json) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (cache_key) DO UPDATE SET
             last_used_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')""",
        (key, song_id, kind, str(path.relative_to(library)), json.dumps(params)),
    )

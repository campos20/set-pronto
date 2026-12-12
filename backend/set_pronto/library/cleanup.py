"""Free disk space by removing processing files nothing uses any more.

Kept: every song's source, all vocal separations of sources still in the library (minutes of work to
redo), and the renders the current song settings and setlist targets point at. Removed: renders from
old key/tempo/edit choices or old loudness targets, previews, temporary decodes, and everything that
belonged to songs deleted from the library.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.errors import Conflict
from ..jobs import repo as jobs_repo
from . import pipeline
from . import repo as library_repo


@dataclass
class CleanupPlan:
    files: list[Path] = field(default_factory=list)
    dirs: list[Path] = field(default_factory=list)
    orphan_sources: list[str] = field(default_factory=list)

    @property
    def bytes(self) -> int:
        total = sum(p.stat().st_size for p in self.files if p.is_file())
        for d in self.dirs:
            total += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        return total


def _size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else 0


def storage_usage(services: Any) -> dict[str, int]:
    paths = services.paths
    return {
        "library_bytes": _size_of(paths.library),
        "models_bytes": _size_of(paths.models),
    }


def make_plan(services: Any) -> CleanupPlan:
    paths, conn = services.paths, services.db.conn()
    lib = paths.library
    keep_renders: set[str] = set()
    keep_peaks: set[str] = set()
    live_sources: set[str] = set()
    targets = {
        pipeline.LoudnessTarget(float(r["target_lufs"]), float(r["target_tp"]))
        for r in conn.execute("SELECT DISTINCT target_lufs, target_tp FROM setlists").fetchall()
    }
    for song in library_repo.list_songs(conn):
        live_sources.add(song["source_sha256"])
        plan = services._plan(song)
        keep_renders.update({plan.base_key, plan.stretched_key, plan.final_key})
        for stem in plan.stems:  # stems mode: every stem's own stretched/final
            keep_renders.update({stem.stretched_key, stem.final_key})
        keep_peaks.update({plan.stretched_peaks, plan.final_peaks, plan.base_peaks})
        # Practice mode: the key and speed it is set to now.
        practice = services._practice_plan(song)
        keep_renders.add(practice.stretched_key)
        keep_peaks.add(practice.stretched_peaks)
        for t in targets:
            keep_renders.add(pipeline.normalized_key(plan, t))

    out = CleanupPlan()
    for kind in ("stretched", "final", "normalized", "stemmix"):
        folder = lib / "renders" / kind
        for f in folder.glob("*.wav") if folder.is_dir() else []:
            if f.stem not in keep_renders:
                out.files.append(f)
    normalized = lib / "renders" / "normalized"
    for d in normalized.iterdir() if normalized.is_dir() else []:
        if d.is_dir() and d.name not in keep_renders:  # normalized stems of a stems-mode song
            out.dirs.append(d)
    for folder in (lib / "renders" / "preview", lib / "decoded"):
        if folder.is_dir():
            out.dirs.append(folder)

    sources = conn.execute("SELECT sha256, ext FROM sources").fetchall()
    for src in sources:
        if src["sha256"] not in live_sources:
            out.orphan_sources.append(src["sha256"])
            out.files.append(paths.source_file(src["sha256"], src["ext"]))
            out.files.append(paths.peaks_file(f"source-{src['sha256']}"))
            out.files.append(paths.peaks_file(f"beats-{src['sha256']}"))
            out.files.extend((lib / "peaks").glob(f"chords-{src['sha256']}-*.json"))
            out.files.extend((lib / "peaks").glob(f"key-{src['sha256']}-*.json"))
            for row in conn.execute(
                "SELECT stems_json FROM separations WHERE source_sha256 = ?", (src["sha256"],)
            ).fetchall():
                stems = json.loads(row["stems_json"]) if row["stems_json"] else {}
                if stems:
                    out.dirs.append((lib / next(iter(stems.values()))).parent)
    peaks_dir = lib / "peaks"
    if peaks_dir.is_dir():
        for f in peaks_dir.glob("*.json"):
            name = f.stem
            if name.startswith(("stretched-", "final-", "stemmix-")) and name not in keep_peaks:
                out.files.append(f)
    out.files = [f for f in dict.fromkeys(out.files) if f.exists()]
    out.dirs = [d for d in dict.fromkeys(out.dirs) if d.exists()]
    return out


def run_cleanup(services: Any) -> dict[str, int]:
    conn = services.db.conn()
    if jobs_repo.find_jobs(conn, "separate", ("queued", "running")) or jobs_repo.find_jobs(
        conn, "render", ("queued", "running")
    ):
        raise Conflict("jobs_running")
    plan = make_plan(services)
    freed = plan.bytes
    for f in plan.files:
        f.unlink(missing_ok=True)
    for d in plan.dirs:
        shutil.rmtree(d, ignore_errors=True)
    lib = services.paths.library
    # Forget renders whose files are gone.
    for row in conn.execute("SELECT cache_key, path FROM renders").fetchall():
        if not (lib / row["path"]).is_file():
            conn.execute("DELETE FROM renders WHERE cache_key = ?", (row["cache_key"],))
    for sha in plan.orphan_sources:
        conn.execute("DELETE FROM separations WHERE source_sha256 = ?", (sha,))
        conn.execute("DELETE FROM sources WHERE sha256 = ?", (sha,))
    return {"freed_bytes": freed}

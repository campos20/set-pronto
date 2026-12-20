"""Setlist use cases: views with per-song readiness, preparing a show, export."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..core.errors import AppError, Conflict, NotFound
from ..jobs import repo as jobs_repo
from ..library import pipeline
from ..library import repo as library_repo
from ..library.service import ACTIVE, Services
from . import repo

EXPORT_FORMATS = ("wav24", "wav16", "wav48", "mp3")


def _target(setlist: Any) -> pipeline.LoudnessTarget:
    return pipeline.LoudnessTarget(float(setlist["target_lufs"]), float(setlist["target_tp"]))


def safe_filename(name: str, limit: int = 80) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", name).strip().strip(".")
    return (cleaned or "untitled")[:limit].strip()


class SetlistService:
    def __init__(self, services: Services) -> None:
        self.s = services

    @property
    def conn(self):
        return self.s.db.conn()

    # ---- views --------------------------------------------------------------------------------

    def _item_state(self, song: Any, plan: pipeline.Plan, key: str) -> dict[str, Any]:
        path = pipeline.normalized_path(self.s.paths, key)
        if path.is_file():
            return {"status": "ready", "loudness": pipeline.loudness_of(self.conn, key)}
        active = jobs_repo.find_jobs(self.conn, "render", ACTIVE, song_id=song["id"], key=key)
        if active:
            job = active[0]
            if job["status"] == "queued" and job["depends_on"]:
                deps = [jobs_repo.get_job(self.conn, d) for d in job["depends_on"]]
                running = [d for d in deps if d["status"] == "running"]
                if running:  # show the separation's progress while the song waits for it
                    d = running[0]
                    return {
                        "status": "running",
                        "job_id": job["id"],
                        "step": d["type"],
                        "progress": d["progress"],
                        "eta_s": d["eta_s"],
                    }
            return {
                "status": job["status"],
                "job_id": job["id"],
                "step": "render",
                "progress": job["progress"],
                "eta_s": job["eta_s"],
            }
        failed = jobs_repo.find_jobs(self.conn, "render", ("failed",), song_id=song["id"], key=key)
        if failed:
            return {
                "status": "failed",
                "job_id": failed[0]["id"],
                "error_code": failed[0]["error_code"],
            }
        return {"status": "none"}

    def view(self, setlist_id: str) -> dict[str, Any]:
        sl = repo.get(self.conn, setlist_id)
        target = _target(sl)
        out_items = []
        total = 0.0
        progress_sum = 0.0
        for row in repo.items(self.conn, setlist_id):
            song = library_repo.get_song(self.conn, row["song_id"])
            plan = self.s._plan(song)
            key = pipeline.normalized_key(plan, target)
            state = self._item_state(song, plan, key)
            settings = plan.settings
            duration = settings.edits.output_duration(
                float(song["duration_s"] or 0), settings.tempo_ratio
            )
            total += duration
            progress_sum += (
                1.0
                if state["status"] == "ready"
                else ((state.get("progress") or 0) * 0.95 if state["status"] == "running" else 0.0)
            )
            out_items.append(
                {
                    "id": row["id"],
                    "position": row["position"],
                    "between_override": row["between_override"],
                    "song": {
                        "id": song["id"],
                        "title": song["title"],
                        "artist": song["artist"],
                        "separation_mode": song["separation_mode"],
                        "pitch_semitones": settings.pitch_semitones,
                        "tempo_ratio": settings.tempo_ratio,
                        "edited": bool(settings.edits.segments),
                    },
                    "duration_s": duration,
                    "stems": [{"name": p.name, "volume": p.volume} for p in plan.stems],
                    **state,
                }
            )
        n = len(out_items)
        ready = sum(1 for i in out_items if i["status"] == "ready")
        return {
            "id": sl["id"],
            "name": sl["name"],
            "between_songs": sl["between_songs"],
            "gap_s": sl["gap_s"],
            "target_lufs": sl["target_lufs"],
            "target_tp": sl["target_tp"],
            "created_at": sl["created_at"],
            "updated_at": sl["updated_at"],
            "items": out_items,
            "item_count": n,
            "ready_count": ready,
            "total_duration_s": total,
            "preparing": any(i["status"] in ACTIVE for i in out_items),
            "progress": progress_sum / n if n else 0.0,
        }

    def summaries(self) -> list[dict[str, Any]]:
        out = []
        for sl in repo.list_all(self.conn):
            v = self.view(sl["id"])
            out.append(
                {
                    k: v[k]
                    for k in (
                        "id",
                        "name",
                        "item_count",
                        "ready_count",
                        "total_duration_s",
                        "preparing",
                        "updated_at",
                    )
                }
            )
        return out

    # ---- preparing for the show ---------------------------------------------------------------

    def prepare(self, setlist_id: str, allow_download: bool) -> dict[str, Any]:
        sl = repo.get(self.conn, setlist_id)
        target = _target(sl)
        songs = []
        seen = set()
        for row in repo.items(self.conn, setlist_id):
            if row["song_id"] not in seen:
                seen.add(row["song_id"])
                songs.append(library_repo.get_song(self.conn, row["song_id"]))

        # Ask once for the whole setlist if models must be downloaded.
        missing: dict[str, int] = {}
        for song in songs:
            plan = self.s._plan(song)
            if not plan.needs_separation or plan.model_id is None:
                continue
            model = self.s.registry.get(plan.model_id)
            if not self.s.store.status(model).installed and not jobs_repo.find_jobs(
                self.conn, "model_download", ACTIVE, model_id=model.id
            ):
                missing[model.id] = self.s.store.missing_bytes(model)
        if missing and not allow_download:
            raise Conflict(
                "model_not_installed", download_bytes=sum(missing.values()), models=sorted(missing)
            )

        queued = 0
        for song in songs:
            plan = self.s._plan(song)
            key = pipeline.normalized_key(plan, target)
            if pipeline.normalized_path(self.s.paths, key).is_file():
                continue
            if jobs_repo.find_jobs(self.conn, "render", ACTIVE, song_id=song["id"], key=key):
                continue
            depends_on: list[str] = []
            if plan.needs_separation:
                result = self.s.request_separation(song["id"], allow_download=True)
                if result.get("job_id"):
                    depends_on = [result["job_id"]]
            jobs_repo.create_job(
                self.conn,
                "render",
                {
                    "song_id": song["id"],
                    "target": "normalized",
                    "key": key,
                    "settings": plan.settings.to_payload(),
                    "target_lufs": target.lufs,
                    "target_tp": target.true_peak_db,
                    "label": song["title"],
                    "setlist_id": setlist_id,
                },
                depends_on=depends_on,
                batch_id=f"setlist:{setlist_id}",
            )
            queued += 1
        self.s.scheduler.wake()
        return {"queued": queued}

    def item_audio(self, setlist_id: str, item_id: str, stem: str | None = None) -> Path:
        """The prepared song (normalized mix), or with `stem` one stem of a stems-mode song."""
        sl = repo.get(self.conn, setlist_id)
        item = repo.get_item(self.conn, setlist_id, item_id)
        song = library_repo.get_song(self.conn, item["song_id"])
        plan = self.s._plan(song)
        key = pipeline.normalized_key(plan, _target(sl))
        path = pipeline.normalized_path(self.s.paths, key)
        if not path.is_file():
            raise NotFound("setlist_item_not_ready")
        if stem is None:
            return path
        if plan.stem(stem) is None:
            raise NotFound("stem_not_ready")
        stem_path = pipeline.normalized_stem_path(self.s.paths, key, stem)
        if not stem_path.is_file():
            raise NotFound("setlist_item_not_ready")
        return stem_path

    # ---- export -------------------------------------------------------------------------------

    def export(
        self,
        setlist_id: str,
        dest_dir: str,
        fmt: str,
        stems: bool = False,
        stem_labels: dict[str, str] | None = None,
        item_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if fmt not in EXPORT_FORMATS:
            raise AppError("export_format_unknown")
        dest = Path(dest_dir)
        if not dest.is_dir():
            raise AppError("export_folder_missing")
        view = self.view(setlist_id)
        if not view["items"]:
            raise Conflict("setlist_empty")
        chosen = {i["id"] for i in view["items"]} if item_ids is None else set(item_ids)
        if chosen - {i["id"] for i in view["items"]}:
            raise NotFound("setlist_item_not_found")
        if any(i["status"] != "ready" for i in view["items"] if i["id"] in chosen):
            raise Conflict("setlist_not_ready")
        labels = stem_labels or {}
        files = []
        for number, i in enumerate(view["items"], start=1):
            if i["id"] not in chosen:
                continue
            entry: dict[str, Any] = {
                "number": number,
                "path": str(self.item_audio(setlist_id, i["id"])),
                "title": i["song"]["title"],
            }
            if stems and i["stems"]:
                # Each stem at its volume in the show mix (the files sum to the song); muted
                # stems are left out.
                entry["stems"] = [
                    {
                        "path": str(self.item_audio(setlist_id, i["id"], st["name"])),
                        "label": safe_filename(labels.get(st["name"]) or st["name"].capitalize()),
                        "volume": st["volume"],
                    }
                    for st in i["stems"]
                    if st["volume"] > 0
                ]
            files.append(entry)
        job_id = jobs_repo.create_job(
            self.conn,
            "export",
            {
                "setlist_id": setlist_id,
                "name": safe_filename(view["name"]),
                "dest_dir": str(dest),
                "format": fmt,
                "files": files,
                "total": view["item_count"],
                "label": view["name"],
            },
        )
        self.s.scheduler.wake()
        return {"job_id": job_id}

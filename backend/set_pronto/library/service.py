"""Library use cases shared by the API: listing songs with their processing state, importing,
requesting vocal removal (with model-download consent), and models overview."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.db import Database
from ..core.errors import AppError, Conflict, NotFound
from ..core.paths import AppPaths
from ..core.system import total_ram_gb
from ..jobs import repo as jobs_repo
from ..jobs.scheduler import Scheduler
from ..jobs.stems import stems_key
from ..separation.registry import ModelSpec, Registry
from ..separation.store import ModelStore
from . import audio
from . import repo as library_repo

ACTIVE = ("queued", "running")


@dataclass
class Services:
    paths: AppPaths
    db: Database
    registry: Registry
    store: ModelStore
    scheduler: Scheduler

    # ---- songs --------------------------------------------------------------------------------

    def _separation_state(self, song: Any, model: ModelSpec | None) -> dict[str, Any]:
        if model is None:
            return {"status": "not_needed"}
        conn = self.db.conn()
        sha = song["source_sha256"]
        stems = library_repo.get_separation(conn, sha, model.id, model.revision)
        if stems:
            return {"status": "ready", "model_id": model.id, "stems": sorted(stems)}
        active = jobs_repo.find_jobs(conn, "separate", ACTIVE, source_sha256=sha, model_id=model.id)
        if active:
            job = active[0]
            waiting_for_model = bool(job["depends_on"]) and job["status"] == "queued"
            return {
                "status": job["status"],
                "model_id": model.id,
                "job_id": job["id"],
                "progress": job["progress"],
                "eta_s": job["eta_s"],
                "waiting_for_model": waiting_for_model,
            }
        failed = jobs_repo.find_jobs(
            conn, "separate", ("failed",), song_id=song["id"], model_id=model.id
        )
        if failed:
            return {
                "status": "failed",
                "model_id": model.id,
                "job_id": failed[0]["id"],
                "error_code": failed[0]["error_code"],
            }
        return {
            "status": "none",
            "model_id": model.id,
            "model_installed": self.store.status(model).installed,
        }

    def song_view(self, song: Any) -> dict[str, Any]:
        model = self.registry.model_for(song["separation_mode"], song["quality"])
        return {
            "id": song["id"],
            "title": song["title"],
            "artist": song["artist"],
            "duration_s": song["duration_s"],
            "original_filename": song["original_filename"],
            "separation_mode": song["separation_mode"],
            "quality": song["quality"],
            "created_at": song["created_at"],
            "separation": self._separation_state(song, model),
        }

    def list_songs(self) -> list[dict[str, Any]]:
        return [self.song_view(s) for s in library_repo.list_songs(self.db.conn())]

    def get_song(self, song_id: str) -> dict[str, Any]:
        return self.song_view(library_repo.get_song(self.db.conn(), song_id))

    def update_song(self, song_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        library_repo.update_song(self.db.conn(), song_id, fields)
        return self.get_song(song_id)

    def delete_song(self, song_id: str) -> None:
        conn = self.db.conn()
        for job in jobs_repo.find_jobs(conn, "separate", ACTIVE, song_id=song_id):
            self.scheduler.cancel(job["id"])
        library_repo.delete_song(conn, song_id)

    def stem_path(self, song_id: str, stem: str) -> Path:
        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        if stem == "original":
            return self.paths.source_file(song["source_sha256"], song["ext"])
        model = self.registry.model_for(song["separation_mode"], song["quality"])
        stems = (
            library_repo.get_separation(conn, song["source_sha256"], model.id, model.revision)
            if model
            else None
        )
        if not stems or stem not in stems:
            raise NotFound("stem_not_ready")
        return self.paths.library / stems[stem]

    def peaks_path(self, song_id: str, stem: str) -> Path:
        song = library_repo.get_song(self.db.conn(), song_id)
        if stem == "original":
            return self.paths.peaks_file(f"source-{song['source_sha256']}")
        model = self.registry.model_for(song["separation_mode"], song["quality"])
        if model is None:
            raise NotFound("stem_not_ready")
        return self.paths.peaks_file(f"stem-{stems_key(song['source_sha256'], model)}-{stem}")

    # ---- import -------------------------------------------------------------------------------

    def import_files(self, paths: list[str]) -> dict[str, Any]:
        conn = self.db.conn()
        batch_id = uuid.uuid4().hex
        jobs, rejected = [], []
        for raw in paths:
            p = Path(raw)
            if p.suffix.lower() not in audio.SUPPORTED_EXTENSIONS:
                rejected.append({"path": raw, "error_code": "unsupported_format"})
            elif not p.is_file():
                rejected.append({"path": raw, "error_code": "file_not_found"})
            else:
                jobs.append(
                    jobs_repo.create_job(
                        conn, "import", {"path": str(p), "label": p.name}, batch_id=batch_id
                    )
                )
        self.scheduler.wake()
        return {"batch_id": batch_id, "job_ids": jobs, "rejected": rejected}

    # ---- separation ---------------------------------------------------------------------------

    def request_separation(self, song_id: str, allow_download: bool) -> dict[str, Any]:
        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        model = self.registry.model_for(song["separation_mode"], song["quality"])
        if model is None:
            raise AppError("separation_not_needed")
        sha = song["source_sha256"]
        if library_repo.get_separation(conn, sha, model.id, model.revision):
            return {"status": "ready"}
        active = jobs_repo.find_jobs(conn, "separate", ACTIVE, source_sha256=sha, model_id=model.id)
        if active:
            return {"status": active[0]["status"], "job_id": active[0]["id"]}

        depends_on: list[str] = []
        if not self.store.status(model).installed:
            downloads = jobs_repo.find_jobs(conn, "model_download", ACTIVE, model_id=model.id)
            if downloads:
                depends_on = [downloads[0]["id"]]
            elif not allow_download:
                raise Conflict(
                    "model_not_installed",
                    model_id=model.id,
                    download_bytes=self.store.missing_bytes(model),
                )
            else:
                depends_on = [self.download_model(model.id)]

        job_id = jobs_repo.create_job(
            conn,
            "separate",
            {
                "song_id": song_id,
                "source_sha256": sha,
                "model_id": model.id,
                "label": song["title"],
            },
            depends_on=depends_on,
        )
        self.scheduler.wake()
        return {"status": "queued", "job_id": job_id}

    # ---- models -------------------------------------------------------------------------------

    def list_models(self) -> list[dict[str, Any]]:
        ram = total_ram_gb()
        conn = self.db.conn()
        out = []
        for m in self.registry.models:
            st = self.store.status(m)
            downloading = jobs_repo.find_jobs(conn, "model_download", ACTIVE, model_id=m.id)
            out.append(
                {
                    "id": m.id,
                    "label_key": m.label_key,
                    "mode": m.mode,
                    "tier": m.tier,
                    "arch": m.arch,
                    "license": m.license,
                    "source_url": m.source_url,
                    "download_bytes": m.size,
                    "installed": st.installed,
                    "size_on_disk": st.size_on_disk,
                    "download_job_id": downloading[0]["id"] if downloading else None,
                    "low_memory_warning": ram < m.min_ram_gb,
                }
            )
        return out

    def download_model(self, model_id: str) -> str:
        model = self.registry.get(model_id)
        conn = self.db.conn()
        existing = jobs_repo.find_jobs(conn, "model_download", ACTIVE, model_id=model.id)
        if existing:
            return existing[0]["id"]
        job_id = jobs_repo.create_job(
            conn, "model_download", {"model_id": model.id, "label": model.label_key}
        )
        self.scheduler.wake()
        return job_id

    def delete_model(self, model_id: str) -> None:
        model = self.registry.get(model_id)
        conn = self.db.conn()
        busy = jobs_repo.find_jobs(
            conn, "separate", ("running",), model_id=model.id
        ) or jobs_repo.find_jobs(conn, "model_download", ACTIVE, model_id=model.id)
        if busy:
            raise Conflict("model_in_use")
        self.store.delete(model)
        conn.execute("DELETE FROM installed_models WHERE model_id = ?", (model.id,))

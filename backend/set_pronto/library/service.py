"""Library use cases shared by the API: listing songs with their processing state, importing,
requesting vocal removal (with model-download consent), and models overview."""

from __future__ import annotations

import contextlib
import json
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..audio.edits import EditList
from ..audio.stretch import needs_stretch
from ..core.db import Database
from ..core.errors import AppError, Conflict, NotFound
from ..core.paths import AppPaths
from ..core.system import total_ram_gb
from ..jobs import repo as jobs_repo
from ..jobs.scheduler import Scheduler
from ..jobs.stems import stems_key
from ..separation.registry import ModelSpec, Registry
from ..separation.store import ModelStore
from . import audio, pipeline, practice
from . import repo as library_repo

ACTIVE = ("queued", "running")
# Whole-song practice renders kept per song (~110 MB each for 4 minutes): going back to a recent
# speed is instant, but trying many of them does not fill the disk.
PRACTICE_RENDERS_KEPT = 4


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

    def _plan(self, song: Any) -> pipeline.Plan:
        return pipeline.make_plan(
            self.paths, self.registry, self.db.conn(), pipeline.Settings.from_song(song)
        )

    def _practice_plan(self, song: Any) -> pipeline.Plan:
        return pipeline.make_plan(
            self.paths, self.registry, self.db.conn(), practice.render_settings(song)
        )

    def _render_state(self, song: Any, plan: pipeline.Plan, target: str) -> dict[str, Any]:
        key = plan.stretched_key if target == "stretched" else plan.final_key
        ready = (
            pipeline.stretched_ready(plan) if target == "stretched" else pipeline.final_ready(plan)
        )
        if ready:
            return {"status": "ready"}
        # Stems mode with pitch/tempo already applied to every stem (or not needed): only a
        # mix of the stems is missing, which the UI may start without asking.
        quick = (
            target == "stretched"
            and plan.is_stems
            and not plan.needs_separation
            and (not plan.needs_stretch or pipeline.stems_stretched_ready(plan))
        )
        conn = self.db.conn()
        active = jobs_repo.find_jobs(conn, "render", ACTIVE, song_id=song["id"], key=key)
        if active:
            job = active[0]
            return {
                "status": job["status"],
                "job_id": job["id"],
                "progress": job["progress"],
                "eta_s": job["eta_s"],
            }
        failed = jobs_repo.find_jobs(conn, "render", ("failed",), song_id=song["id"], key=key)
        if failed:
            return {
                "status": "failed",
                "job_id": failed[0]["id"],
                "error_code": failed[0]["error_code"],
            }
        return {"status": "blocked" if plan.needs_separation else "none", "quick": quick}

    def song_view(self, song: Any) -> dict[str, Any]:
        model = self.registry.model_for(song["separation_mode"], song["quality"])
        plan = self._plan(song)
        settings = plan.settings
        source_duration = float(song["duration_s"] or 0)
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
            "pitch_semitones": settings.pitch_semitones,
            "tempo_ratio": settings.tempo_ratio,
            "preserve_formants": settings.preserve_formants,
            "bpm": song["bpm"],
            "edits": json.loads(settings.edits_json),
            "stem_volumes": pipeline.stem_volumes(model, settings.stem_volumes_json),
            "output_duration_s": settings.edits.output_duration(
                source_duration, settings.tempo_ratio
            ),
            "stretched": self._render_state(song, plan, "stretched"),
            "final": self._render_state(song, plan, "final"),
            "leadsheet": self._leadsheet_state(song),
            "practice": {
                **practice.parse_practice(song["practice_json"]).model_dump(),
                "audio": self._render_state(song, self._practice_plan(song), "stretched"),
            },
            "setlist_count": self._setlist_count(song["id"]),
        }

    def _leadsheet_state(self, song: Any) -> dict[str, Any]:
        jobs = jobs_repo.find_jobs(
            self.db.conn(), "leadsheet", (*ACTIVE, "done", "failed"), song_id=song["id"]
        )
        if not jobs:
            return {"status": "none"}
        job = jobs[0]
        state: dict[str, Any] = {"status": job["status"], "job_id": job["id"]}
        if job["status"] in ACTIVE:
            state |= {
                "progress": job["progress"],
                "eta_s": job["eta_s"],
                "waiting_for_model": bool(job["depends_on"]) and job["status"] == "queued",
            }
        elif job["status"] == "done":
            result = job["result"] or {}
            state |= {k: result.get(k) for k in ("path", "bars", "key", "time_signature")}
        else:
            state["error_code"] = job["error_code"]
        return state

    def _setlist_count(self, song_id: str) -> int:
        from ..setlists.repo import count_for_song

        return count_for_song(self.db.conn(), song_id)

    def list_songs(self) -> list[dict[str, Any]]:
        return [self.song_view(s) for s in library_repo.list_songs(self.db.conn())]

    def get_song(self, song_id: str) -> dict[str, Any]:
        return self.song_view(library_repo.get_song(self.db.conn(), song_id))

    def update_song(self, song_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        fields = dict(fields)
        if "edits" in fields:
            edits = EditList.model_validate(fields.pop("edits"))
            song = library_repo.get_song(self.db.conn(), song_id)
            if (
                song["duration_s"]
                and edits.segments
                and (edits.segments[-1].src_start >= float(song["duration_s"]))
            ):
                raise AppError("edits_out_of_range")
            fields["edits_json"] = edits.model_dump_json()
        if fields.get("stem_volumes") is not None:
            song = library_repo.get_song(self.db.conn(), song_id)
            volumes = pipeline.parse_volumes(song["stem_volumes_json"])
            volumes.update({k: round(float(v), 3) for k, v in fields.pop("stem_volumes").items()})
            fields["stem_volumes_json"] = json.dumps(volumes, sort_keys=True)
        fields.pop("stem_volumes", None)
        if fields.get("practice") is not None:
            settings = practice.PracticeSettings.model_validate(fields.pop("practice"))
            fields["practice_json"] = settings.model_dump_json()
        fields.pop("practice", None)
        if "key" in fields:
            key = fields.pop("key")
            fields["key_json"] = json.dumps(key) if key else ""
        if "preserve_formants" in fields and fields["preserve_formants"] is not None:
            fields["preserve_formants"] = int(bool(fields["preserve_formants"]))
        library_repo.update_song(self.db.conn(), song_id, fields)
        return self.get_song(song_id)

    def delete_song(self, song_id: str) -> None:
        conn = self.db.conn()
        for job_type in ("separate", "render"):
            for job in jobs_repo.find_jobs(conn, job_type, ACTIVE, song_id=song_id):
                self.scheduler.cancel(job["id"])
        library_repo.delete_song(conn, song_id)

    def stem_path(self, song_id: str, stem: str) -> Path:
        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        if stem in ("edit_base", "final"):
            plan = self._plan(song)
            path = plan.final_path if stem == "final" else plan.stretched_path
            if path is None or not path.is_file():
                raise NotFound("stem_not_ready")
            return path
        if stem == "practice":
            plan = self._practice_plan(song)
            path = plan.stretched_path
            if path is None or not path.is_file():
                raise NotFound("stem_not_ready")
            if path.suffix.lower() in (".aif", ".aiff"):  # Chromium cannot play AIFF
                decoded = self.paths.library / "decoded" / f"{plan.base_key}.wav"
                return decoded if decoded.is_file() else audio.decode_to_wav(path, decoded)
            return path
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

    def save_original(self, song_id: str, dest_path: str) -> Path:
        """Copy the source file as it was imported: no processing and no re-encoding."""
        song = library_repo.get_song(self.db.conn(), song_id)
        src = self.paths.source_file(song["source_sha256"], song["ext"])
        if not src.is_file():
            raise NotFound("file_not_found")
        dest = Path(dest_path)
        if not dest.is_absolute() or dest.suffix.lower() != song["ext"].lower():
            raise AppError("export_failed")
        if not dest.parent.is_dir():
            raise AppError("export_folder_missing")
        # Never write inside the library: its files are found by content hash.
        if dest.resolve().is_relative_to(self.paths.library.resolve()):
            raise AppError("export_folder_unwritable")
        tmp = dest.with_name(f".{uuid.uuid4().hex}.part")
        try:
            shutil.copyfile(src, tmp)
            tmp.replace(dest)
        except OSError as exc:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            raise AppError("export_folder_unwritable", str(exc)) from exc
        return dest

    def peaks_path(self, song_id: str, stem: str) -> Path:
        song = library_repo.get_song(self.db.conn(), song_id)
        if stem in ("edit_base", "final"):
            plan = self._plan(song)
            return self.paths.peaks_file(
                plan.final_peaks if stem == "final" else plan.stretched_peaks
            )
        if stem in ("original", "practice"):  # practice mode's timeline is in source time
            return self.paths.peaks_file(f"source-{song['source_sha256']}")
        model = self.registry.model_for(song["separation_mode"], song["quality"])
        if model is None:
            raise NotFound("stem_not_ready")
        return self.paths.peaks_file(f"stem-{stems_key(song['source_sha256'], model)}-{stem}")

    # ---- pitch/tempo, edits and rendering -----------------------------------------------------

    def request_practice_render(self, song_id: str) -> dict[str, Any]:
        """The whole original at the practice key and speed. The musician may try several speeds in
        a row: one still rendering that is no longer wanted gives way to the new one."""
        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        plan = self._practice_plan(song)
        state = self._render_state(song, plan, "stretched")
        if state["status"] in ("ready", "queued", "running"):
            return {"status": state["status"], "job_id": state.get("job_id")}
        show_key = self._plan(song).stretched_key
        for job in jobs_repo.find_jobs(conn, "render", ACTIVE, song_id=song_id, practice=True):
            if job["payload"]["key"] != show_key:
                self.scheduler.cancel(job["id"])
        self._prune_practice_renders(song_id, keep={plan.stretched_key, show_key})
        job_id = jobs_repo.create_job(
            conn,
            "render",
            {
                "song_id": song_id,
                "target": "stretched",
                "key": plan.stretched_key,
                "settings": plan.settings.to_payload(),
                "practice": True,
                "label": song["title"],
            },
        )
        self.scheduler.wake()
        return {"status": "queued", "job_id": job_id}

    def _prune_practice_renders(self, song_id: str, keep: set[str]) -> None:
        conn = self.db.conn()
        folder = self.paths.library / "renders" / "stretched"
        # Any status: the audio is complete a moment before its job ends, so a job replaced right
        # then is still running, or cancelled.
        started = jobs_repo.find_jobs(
            conn, "render", ("running", "done", "cancelled"), song_id=song_id, practice=True
        )
        keys = dict.fromkeys(job["payload"]["key"] for job in started)
        recent = [key for key in keys if (folder / f"{key}.wav").exists()]
        # What cancelled renders had written so far.
        for job in jobs_repo.find_jobs(
            conn, "render", ("cancelled",), song_id=song_id, practice=True
        ):
            if job["payload"]["key"] not in keep:
                with contextlib.suppress(OSError):
                    (folder / f"{job['payload']['key']}.tmp.wav").unlink(missing_ok=True)
        for key in recent[PRACTICE_RENDERS_KEPT - 1 :]:  # - 1: one more is about to be made
            if key in keep:
                continue
            # Windows cannot delete a file being played: it goes next time (or in "Free up space").
            with contextlib.suppress(OSError):
                (folder / f"{key}.wav").unlink(missing_ok=True)
                self.paths.peaks_file(f"stretched-{key}").unlink(missing_ok=True)
                conn.execute("DELETE FROM renders WHERE cache_key = ?", (key,))

    def request_render(self, song_id: str, target: str) -> dict[str, Any]:
        if target == "practice":
            return self.request_practice_render(song_id)
        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        plan = self._plan(song)
        state = self._render_state(song, plan, target)
        if state["status"] in ("ready", "queued", "running"):
            return {"status": state["status"], "job_id": state.get("job_id")}
        if (
            target == "stretched"
            and not plan.needs_stretch
            and not plan.needs_separation
            and not plan.is_stems  # stems mode: the mix of the stems must be written first
        ):
            return {"status": "ready", "job_id": None}

        depends_on: list[str] = []
        if plan.needs_separation:
            separations = jobs_repo.find_jobs(
                conn,
                "separate",
                ACTIVE,
                source_sha256=song["source_sha256"],
                model_id=plan.model_id or "",
            )
            if not separations:
                raise Conflict("separation_required")
            depends_on = [separations[0]["id"]]
        key = plan.stretched_key if target == "stretched" else plan.final_key
        job_id = jobs_repo.create_job(
            conn,
            "render",
            {
                "song_id": song_id,
                "target": target,
                "key": key,
                "settings": plan.settings.to_payload(),
                "label": song["title"],
            },
            depends_on=depends_on,
        )
        self.scheduler.wake()
        return {"status": "queued", "job_id": job_id}

    def beats(self, song_id: str) -> dict[str, Any]:
        """Beat times in source seconds (+ BPM). Starts detection if it has not run yet."""
        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        sha = song["source_sha256"]
        path = self.paths.peaks_file(f"beats-{sha}")
        if path.is_file():
            return {"status": "ready", **json.loads(path.read_text("utf-8"))}
        self._request_analysis(song)
        return {"status": "pending", "bpm": None, "beats": []}

    def _request_analysis(self, song: Any) -> None:
        conn = self.db.conn()
        sha = song["source_sha256"]
        if not jobs_repo.find_jobs(conn, "analyze", ACTIVE, source_sha256=sha):
            jobs_repo.create_job(
                conn,
                "analyze",
                {"source_sha256": sha, "song_id": song["id"], "label": song["title"]},
            )
            self.scheduler.wake()

    def song_info(self, song_id: str) -> dict[str, Any]:
        """Facts about the recording. Key and tuning are found by the analysis that runs after an
        import; songs analyzed by an older version get it the first time this is asked for."""
        from ..jobs.handlers.analyze import key_file
        from ..setlists.repo import names_for_song

        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        sha = song["source_sha256"]
        source = library_repo.get_source(conn, sha)
        corrected = json.loads(song["key_json"]) if song["key_json"] else None
        info = {
            "key": corrected,
            "key_corrected": corrected is not None,
            "format": source["ext"].lstrip(".").upper(),
            "sample_rate": source["sample_rate"],
            "channels": source["channels"],
            "origin_url": source["origin_url"],
            "added_at": song["created_at"],
            "setlists": names_for_song(conn, song_id),
        }
        path = key_file(self.paths, sha)
        if path.is_file():
            found = json.loads(path.read_text("utf-8"))
            detected = self._key_from_chords(sha) or found["key"]
            return {
                **info,
                "status": "ready",
                "key": corrected or detected,
                "detected_key": detected,
                "tuning_cents": found["tuning_cents"],
            }
        last = jobs_repo.find_jobs(
            conn, "analyze", (*ACTIVE, "done", "failed", "cancelled"), source_sha256=sha
        )
        if last and last[0]["status"] in ("failed", "cancelled"):
            return {**info, "status": "failed"}  # asking again could fail again, forever
        self._request_analysis(song)
        return {**info, "status": "pending"}

    def _key_from_chords(self, sha: str) -> dict[str, Any] | None:
        """The key the lead sheet uses, when the chords were already recognized: more reliable,
        and the two never disagree on screen."""
        from ..jobs.handlers.leadsheet import analysis_file
        from ..leadsheet import sheet

        path = analysis_file(self.paths, sha, self.registry.chord_model())
        if not path.is_file():
            return None
        analysis = json.loads(path.read_text("utf-8"))
        segments = [tuple(s) for s in analysis["segments"]]
        lead = sheet.build(title="", artist=None, beats=analysis["beats"], segments=segments)
        if not lead.measures:
            return None
        tonic = (lead.fifths * 7 + (9 if lead.mode == "minor" else 0)) % 12
        return {"tonic": tonic, "mode": lead.mode}

    def preview(
        self,
        song_id: str,
        start_s: float,
        duration_s: float,
        semitones: float,
        tempo_ratio: float,
        preserve_formants: bool,
        original: bool = False,
    ) -> Path:
        """A short excerpt with pitch/tempo applied, for listening before rendering.

        Uses the same R3 engine as the final render: R2 measured 6-26 cents flat on pure tones,
        and R3 takes only ~1 s for a 20 s excerpt.

        `original`: from the original recording, whatever the song's separation mode (practice mode
        plays the part on repeat with it while the whole song renders).

        `start_s` is in source time. Previews are cached and pruned to the most recent few.
        """
        from ..audio import stretch as rb
        from ..core.hashing import cache_key

        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        plan = self._practice_plan(song) if original else self._plan(song)
        if plan.base_path is None:
            raise Conflict("separation_required")
        duration_s = max(3.0, min(duration_s, 60.0))
        start_s = max(0.0, min(start_s, float(song["duration_s"] or 0) - 1.0))
        out_dir = self.paths.library / "renders" / "preview"
        key = cache_key(
            "preview",
            plan.base_key,
            round(start_s, 2),
            round(duration_s, 2),
            round(semitones, 4),
            round(tempo_ratio, 6),
            preserve_formants,
        )
        dest = out_dir / f"{key}.wav"
        if dest.is_file():
            return dest
        excerpt = out_dir / f"{key}.src.wav"
        if plan.is_stems:
            self._stems_excerpt(plan, excerpt, start_s, duration_s)
        else:
            audio.extract_excerpt(plan.base_path, excerpt, start_s, duration_s)
        try:
            if needs_stretch(semitones, tempo_ratio):
                rb.stretch(excerpt, dest, semitones, tempo_ratio, preserve_formants, engine="fine")
            else:
                excerpt.replace(dest)
        finally:
            excerpt.unlink(missing_ok=True)
        previews = sorted(out_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        for old in previews[:-10]:
            old.unlink(missing_ok=True)
        return dest

    @staticmethod
    def _stems_excerpt(plan: pipeline.Plan, dest: Path, start_s: float, duration_s: float) -> None:
        """Stems mode: the excerpt of every stem, mixed at the song's volumes (a few seconds, so
        it is fine in the API process; the whole-song mix is written by render jobs)."""
        from ..audio.mix import mix_files

        parts = []
        try:
            for stem in plan.stems:
                assert stem.base_path is not None
                part = dest.with_name(f"{dest.stem}.{stem.name}.wav")
                audio.extract_excerpt(stem.base_path, part, start_s, duration_s)
                parts.append((part, stem.volume))
            mix_files(parts, dest)
        finally:
            for part, _ in parts:
                part.unlink(missing_ok=True)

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

    def import_url(self, url: str) -> str:
        from ..youtube.download import normalize_url

        canonical = normalize_url(url)  # rejects anything that is not a YouTube video link
        job_id = jobs_repo.create_job(
            self.db.conn(), "youtube_import", {"url": canonical, "label": canonical}
        )
        self.scheduler.wake()
        return job_id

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

    # ---- lead sheets --------------------------------------------------------------------------

    def request_leadsheet(
        self, song_id: str, dest_path: str, allow_download: bool, time_signature: str = "auto"
    ) -> dict[str, Any]:
        conn = self.db.conn()
        song = library_repo.get_song(conn, song_id)
        dest = Path(dest_path)
        if not dest.is_absolute() or dest.suffix.lower() != ".musicxml":
            raise AppError("leadsheet_destination_invalid")
        if not dest.parent.is_dir():
            raise AppError("leadsheet_destination_missing")
        active = jobs_repo.find_jobs(conn, "leadsheet", ACTIVE, song_id=song_id)
        if active:
            return {"status": active[0]["status"], "job_id": active[0]["id"]}

        model = self.registry.chord_model()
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

        settings = pipeline.Settings.from_song(song)
        job_id = jobs_repo.create_job(
            conn,
            "leadsheet",
            {
                "song_id": song_id,
                "source_sha256": song["source_sha256"],
                "model_id": model.id,
                "settings": {
                    "pitch_semitones": settings.pitch_semitones,
                    "tempo_ratio": settings.tempo_ratio,
                    "edits_json": settings.edits_json,
                },
                "key": json.loads(song["key_json"]) if song["key_json"] else None,
                "duration_s": song["duration_s"],
                "title": song["title"],
                "artist": song["artist"],
                "time_signature": time_signature,
                "dest_path": str(dest),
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
        busy = (
            jobs_repo.find_jobs(conn, "separate", ("running",), model_id=model.id)
            or jobs_repo.find_jobs(conn, "leadsheet", ("running",), model_id=model.id)
            or jobs_repo.find_jobs(conn, "model_download", ACTIVE, model_id=model.id)
        )
        if busy:
            raise Conflict("model_in_use")
        self.store.delete(model)
        conn.execute("DELETE FROM installed_models WHERE model_id = ?", (model.id,))

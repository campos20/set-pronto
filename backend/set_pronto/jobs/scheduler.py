"""Runs queued jobs as `run-job` subprocesses: one heavy slot, two light slots.

State lives in SQLite, so the queue survives restarts: jobs that were running when the app stopped
go back to 'queued' on the next start and run again (handlers are idempotent).
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any

from ..core.db import Database
from ..core.selfcmd import no_window_kwargs, self_command
from . import protocol
from . import repo as jobs_repo

log = logging.getLogger(__name__)

Publish = Callable[[dict[str, Any]], None]
CommandFactory = Callable[[str], list[str]]

PROGRESS_DB_INTERVAL_S = 0.5
# Total wait in stop(). Electron force-kills the backend 3 s after asking it to quit (sidecar.ts).
STOP_TIMEOUT_S = 2.5
# Job types whose completion changes what the library shows.
LIBRARY_JOB_TYPES = {"import", "youtube_import", "separate", "render", "analyze"}
# A native crash (segfault in onnxruntime/CoreML, MPS...) cannot be caught inside the job,
# so these jobs are retried once automatically with the GPU disabled.
CPU_RETRY_JOB_TYPES = {"separate"}


def default_command(job_id: str) -> list[str]:
    return self_command("run-job", job_id)


class Scheduler:
    def __init__(
        self,
        database: Database,
        publish: Publish,
        command: CommandFactory = default_command,
        slots: dict[str, int] | None = None,
    ) -> None:
        self.db = database
        self.publish = publish
        self.command = command
        self.slots = slots or dict(protocol.SLOTS)
        self._procs: dict[str, subprocess.Popen] = {}
        self._classes: dict[str, str] = {}
        self._watchers: list[threading.Thread] = []
        self._cancelled: set[str] = set()
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- lifecycle ----------------------------------------------------------------------------

    def start(self) -> None:
        n = jobs_repo.requeue_interrupted(self.db.conn())
        if n:
            log.info("Requeued %d interrupted job(s)", n)
        self._thread = threading.Thread(target=self._loop, name="job-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop scheduling and kill running jobs. They stay 'running' and are requeued on start."""
        deadline = time.monotonic() + STOP_TIMEOUT_S
        self._stop.set()
        self._wake.set()
        # Wait for the loop first, so it cannot launch a job after the running ones are killed.
        if self._thread:
            self._thread.join(timeout=STOP_TIMEOUT_S)
        with self._lock:
            procs = list(self._procs.values())
            watchers = list(self._watchers)
        for p in procs:
            p.kill()
        # The caller closes the database next, and SQLite can crash the whole process if a
        # connection is closed while a watcher is still using it.
        for t in watchers:
            t.join(timeout=max(0.0, deadline - time.monotonic()))
        if any(t.is_alive() for t in watchers):
            log.warning("Some job watchers did not stop in time")

    def wake(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._schedule()
            except Exception:
                log.exception("Scheduler iteration failed")
            self._wake.wait(1.0)
            self._wake.clear()

    # ---- scheduling ---------------------------------------------------------------------------

    def _running_in(self, cls: str) -> int:
        return sum(1 for c in self._classes.values() if c == cls)

    def _schedule(self) -> None:
        conn = self.db.conn()
        with self._lock:
            for job in jobs_repo.queued_jobs(conn):
                cls = protocol.JOB_CLASSES.get(job["type"], protocol.LIGHT)
                deps = jobs_repo.statuses(conn, job["depends_on"])
                if any(s in ("failed", "cancelled") for s in deps.values()):
                    jobs_repo.finish(conn, job["id"], "failed", error_code="dependency_failed")
                    self._publish_job(job["id"])
                    continue
                if any(s != "done" for s in deps.values()) or len(deps) < len(job["depends_on"]):
                    continue
                if self._running_in(cls) >= self.slots.get(cls, 1):
                    continue
                self._launch(job["id"], cls)

    def _launch(self, job_id: str, cls: str) -> None:
        conn = self.db.conn()
        jobs_repo.mark_running(conn, job_id)
        try:
            proc = subprocess.Popen(
                self.command(job_id),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=None,  # inherit: job logs land in the backend's stderr → Electron's log
                text=True,
                encoding="utf-8",
                errors="replace",
                **no_window_kwargs(),
            )
        except OSError as exc:
            log.exception("Could not start job %s", job_id)
            jobs_repo.finish(
                conn, job_id, "failed", error_code="job_spawn_failed", error_message=str(exc)
            )
            self._publish_job(job_id)
            return
        self._procs[job_id] = proc
        self._classes[job_id] = cls
        log.info("Started job %s (pid %d)", job_id, proc.pid)
        self._publish_job(job_id)
        watcher = threading.Thread(
            target=self._watch, args=(job_id, proc), name=f"job-{job_id[:8]}", daemon=True
        )
        self._watchers = [t for t in self._watchers if t.is_alive()]
        watcher.start()
        self._watchers.append(watcher)

    def _watch(self, job_id: str, proc: subprocess.Popen) -> None:
        conn = self.db.conn()
        result: dict[str, Any] | None = None
        error: dict[str, Any] | None = None
        last_db = 0.0
        assert proc.stdout is not None
        for line in proc.stdout:
            event = protocol.decode(line)
            if event is None:
                continue
            kind = event.get("event")
            if kind == "progress":
                progress = float(event.get("progress") or 0)
                eta = event.get("eta_s")
                now = time.monotonic()
                if now - last_db >= PROGRESS_DB_INTERVAL_S:
                    jobs_repo.set_progress(conn, job_id, progress, eta)
                    last_db = now
                self.publish(
                    {"type": "job_progress", "job_id": job_id, "progress": progress, "eta_s": eta}
                )
            elif kind == "result":
                result = event.get("result") or {}
            elif kind == "error":
                error = event
        code = proc.wait()

        with self._lock:
            self._procs.pop(job_id, None)
            self._classes.pop(job_id, None)
            cancelled = job_id in self._cancelled
            self._cancelled.discard(job_id)
        if self._stop.is_set() and not cancelled:
            return  # app shutting down: leave it 'running' so it is requeued next start

        if cancelled:
            jobs_repo.finish(conn, job_id, "cancelled")
        elif result is not None and code == 0:
            jobs_repo.finish(conn, job_id, "done", result=result)
        elif error is not None:
            jobs_repo.finish(
                conn,
                job_id,
                "failed",
                error_code=error.get("error_code"),
                error_message=error.get("message"),
            )
        elif self._retry_on_cpu(job_id, code):
            return
        else:
            jobs_repo.finish(
                conn, job_id, "failed", error_code="job_crashed", error_message=f"exit code {code}"
            )
        log.info("Job %s finished (exit %s)", job_id, code)
        job = self._publish_job(job_id)
        if job and job["status"] == "done" and job["type"] in LIBRARY_JOB_TYPES:
            self.publish({"type": "library_changed"})
        self.wake()

    def _retry_on_cpu(self, job_id: str, code: int) -> bool:
        conn = self.db.conn()
        job = jobs_repo.get_job(conn, job_id)
        if job["type"] not in CPU_RETRY_JOB_TYPES or job["payload"].get("force_cpu"):
            return False
        log.warning("Job %s crashed (exit %s); retrying on CPU", job_id, code)
        jobs_repo.set_payload(conn, job_id, {**job["payload"], "force_cpu": True})
        jobs_repo.requeue_running(conn, job_id)
        self._publish_job(job_id)
        self.wake()
        return True

    # ---- user actions -------------------------------------------------------------------------

    def cancel(self, job_id: str) -> None:
        conn = self.db.conn()
        job = jobs_repo.get_job(conn, job_id)
        with self._lock:
            if job["status"] == "queued":
                jobs_repo.finish(conn, job_id, "cancelled")
                self._publish_job(job_id)
            elif job["status"] == "running" and job_id in self._procs:
                self._cancelled.add(job_id)
                self._procs[job_id].kill()
        # Jobs waiting on this one can never run now.
        for dep in jobs_repo.dependents(conn, job_id):
            if dep["status"] == "queued":
                self.cancel(dep["id"])

    def retry(self, job_id: str) -> None:
        conn = self.db.conn()
        jobs_repo.requeue(conn, job_id)
        self._publish_job(job_id)
        for dep in jobs_repo.dependents(conn, job_id):
            if dep["status"] == "cancelled" or dep.get("error_code") == "dependency_failed":
                jobs_repo.requeue(conn, dep["id"])
                self._publish_job(dep["id"])
        self.wake()

    def active_count(self) -> int:
        with self._lock:
            return len(self._procs)

    def _publish_job(self, job_id: str) -> dict[str, Any] | None:
        try:
            job = jobs_repo.get_job(self.db.conn(), job_id)
        except Exception:
            return None
        self.publish({"type": "job", "job": job})
        return job

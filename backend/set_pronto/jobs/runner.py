"""Entry point of `set-pronto-backend run-job <id>` (one job per process)."""

from __future__ import annotations

import importlib
import logging
import os
import sys
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, TextIO

from ..core import db
from ..core.binaries import prepend_bin_dir_to_path
from ..core.errors import AppError
from ..core.paths import AppPaths, resolve_paths
from . import protocol
from . import repo as jobs_repo

log = logging.getLogger(__name__)

HANDLERS = {
    "import": "set_pronto.jobs.handlers.import_audio",
    "model_download": "set_pronto.jobs.handlers.model_download",
    "separate": "set_pronto.jobs.handlers.separate",
    "render": "set_pronto.jobs.handlers.render",
    "analyze": "set_pronto.jobs.handlers.analyze",
    "export": "set_pronto.jobs.handlers.export",
    "youtube_import": "set_pronto.jobs.handlers.youtube_import",
    "update_downloader": "set_pronto.jobs.handlers.update_downloader",
    "leadsheet": "set_pronto.jobs.handlers.leadsheet",
}

PROGRESS_INTERVAL_S = 0.25


@dataclass
class JobContext:
    job_id: str
    payload: dict[str, Any]
    paths: AppPaths
    database: db.Database
    out: TextIO
    _started: float = field(default_factory=time.monotonic)
    _last_emit: float = 0.0

    @property
    def conn(self):
        return self.database.conn()

    def progress(self, fraction: float) -> None:
        fraction = max(0.0, min(1.0, fraction))
        now = time.monotonic()
        if fraction < 1.0 and now - self._last_emit < PROGRESS_INTERVAL_S:
            return
        self._last_emit = now
        elapsed = now - self._started
        eta = elapsed * (1 - fraction) / fraction if fraction > 0.02 and elapsed > 2 else None
        self.emit(
            {
                "event": "progress",
                "progress": round(fraction, 4),
                "eta_s": round(eta, 1) if eta is not None else None,
            }
        )

    def emit(self, event: dict[str, Any]) -> None:
        self.out.write(protocol.encode(event))
        self.out.flush()


def _claim_stdout() -> TextIO:
    """Keep the real stdout for protocol lines; send everything else written to fd 1 to stderr."""
    events = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return events


def run_job(job_id: str) -> int:
    out = _claim_stdout()
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s [%(process)d] %(name)s: %(message)s",
    )
    prepend_bin_dir_to_path()
    paths = resolve_paths().ensure()
    database = db.Database(paths.database)

    def fail(code: str, message: str) -> int:
        out.write(protocol.encode({"event": "error", "error_code": code, "message": message}))
        out.flush()
        return 1

    try:
        job = jobs_repo.get_job(database.conn(), job_id)
        module = HANDLERS.get(job["type"])
        if module is None:
            return fail("job_type_unknown", job["type"])
        ctx = JobContext(
            job_id=job_id, payload=job["payload"], paths=paths, database=database, out=out
        )
        result = importlib.import_module(module).run(ctx)
        ctx.emit({"event": "result", "result": result or {}})
        return 0
    except AppError as exc:
        log.warning("Job %s failed: %s (%s)", job_id, exc.error_code, exc)
        return fail(exc.error_code, str(exc))
    except MemoryError:
        return fail("out_of_memory", "MemoryError")
    except Exception as exc:
        log.error("Job %s crashed:\n%s", job_id, traceback.format_exc())
        return fail("internal_error", f"{type(exc).__name__}: {exc}")
    finally:
        database.close()

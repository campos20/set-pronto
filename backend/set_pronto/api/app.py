from __future__ import annotations

import asyncio
import hmac
import logging
import platform
import sys
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .. import __version__
from ..core import db
from ..core.device import DeviceInfo, probe_device
from ..core.errors import AppError
from ..core.paths import AppPaths
from ..jobs.scheduler import CommandFactory, Scheduler, default_command
from ..library.service import Services
from ..separation.registry import load_registry
from ..separation.store import ModelStore
from .events import EventBroker
from .routes import router

log = logging.getLogger(__name__)

TOKEN_HEADER = "X-Set-Pronto-Token"
# Endpoints reachable without the token (used by Electron's readiness check only).
PUBLIC_PATHS = {"/health"}


class Health(BaseModel):
    status: Literal["ok"]
    version: str


class Device(BaseModel):
    status: Literal["detecting", "ready"]
    kind: Literal["cuda", "mps", "cpu"] | None = None
    name: str | None = None
    torch_version: str | None = None
    error: str | None = None


class SystemInfo(BaseModel):
    version: str
    python: str
    platform: str
    machine: str
    frozen: bool
    schema_version: int
    library_dir: str
    cache_dir: str
    log_dir: str
    device: Device


class ErrorBody(BaseModel):
    error_code: str
    message: str | None = None


def create_app(
    paths: AppPaths,
    token: str,
    device_probe: Callable[[], DeviceInfo] = probe_device,
    job_command: CommandFactory = default_command,
) -> FastAPI:
    state: dict = {"device": None}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        paths.ensure()
        database = db.Database(paths.database)
        db.migrate(database.conn())
        broker = EventBroker(asyncio.get_running_loop())
        scheduler = Scheduler(database, broker.publish, command=job_command)
        registry = load_registry()
        app.state.db = database
        app.state.broker = broker
        app.state.services = Services(
            paths=paths,
            db=database,
            registry=registry,
            store=ModelStore(paths.models, registry),
            scheduler=scheduler,
        )
        scheduler.start()

        async def detect():
            state["device"] = await asyncio.to_thread(device_probe)
            log.info("Device: %s", state["device"])

        task = asyncio.create_task(detect())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.to_thread(scheduler.stop)
            database.close()

    app = FastAPI(title="Set Pronto backend", version=__version__, lifespan=lifespan)
    app.include_router(router)

    @app.middleware("http")
    async def require_token(request: Request, call_next):
        if request.method == "OPTIONS" or request.url.path in PUBLIC_PATHS:
            return await call_next(request)
        supplied = request.headers.get(TOKEN_HEADER) or request.query_params.get("token") or ""
        if not hmac.compare_digest(supplied.encode(), token.encode()):
            return JSONResponse(status_code=401, content={"error_code": "unauthorized"})
        return await call_next(request)

    # Added after the token check so it wraps it: even 401s carry CORS headers.
    # The token is the real protection; CORS only lets the renderer (dev server or file://) in.
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^(null|https?://(localhost|127\.0\.0\.1)(:\d+)?)$",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": exc.error_code, "details": exc.details},
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"error_code": "internal_error"})

    @app.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", version=__version__)

    @app.get("/system/info", response_model=SystemInfo)
    def system_info(request: Request) -> SystemInfo:
        d = state["device"]
        device = (
            Device(status="detecting")
            if d is None
            else Device(
                status="ready",
                kind=d["device"],
                name=d["name"],
                torch_version=d["torch_version"],
                error=d["error"],
            )
        )
        return SystemInfo(
            version=__version__,
            python=platform.python_version(),
            platform=sys.platform,
            machine=platform.machine(),
            frozen=bool(getattr(sys, "frozen", False)),
            schema_version=db.schema_version(request.app.state.db.conn()),
            library_dir=str(paths.library),
            cache_dir=str(paths.cache),
            log_dir=str(paths.logs),
            device=device,
        )

    return app

"""Entry point of the sidecar binary.

    set-pronto-backend serve [--port 0] [--token T] [--watch-stdin]
    set-pronto-backend device          # print device info as JSON (imports torch)
    set-pronto-backend run-job <id>    # run one job (spawned by the scheduler)
    set-pronto-backend openapi         # print the OpenAPI schema (for TS type generation)

`serve` prints one JSON line on stdout once it is listening:
    {"event": "ready", "port": 54321}
Electron reads that line to learn the port, then polls GET /health.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import socket
import sys
import threading
from pathlib import Path

log = logging.getLogger("set_pronto")


def _emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def _watch_stdin_then_exit() -> None:
    """Exit when the parent (Electron) goes away: its end of our stdin pipe closes."""

    def run():
        try:
            while sys.stdin.read(4096):
                pass
        except Exception:
            pass
        log.info("Parent process gone (stdin closed); exiting")
        os._exit(0)

    threading.Thread(target=run, name="stdin-watchdog", daemon=True).start()


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .api.app import create_app
    from .core.binaries import prepend_bin_dir_to_path
    from .core.logging import setup_logging
    from .core.paths import resolve_paths

    prepend_bin_dir_to_path()
    paths = resolve_paths().ensure()
    log_file = setup_logging(paths.logs)
    token = args.token or os.environ.get("SET_PRONTO_TOKEN") or secrets.token_urlsafe(32)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))
    sock.listen(128)
    port = sock.getsockname()[1]
    log.info("Starting backend on 127.0.0.1:%d (log: %s)", port, log_file)

    if args.watch_stdin:
        _watch_stdin_then_exit()

    app = create_app(paths, token)
    config = uvicorn.Config(app, log_config=None, access_log=False, lifespan="on")

    class AnnouncingServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if not self.should_exit:
                _emit({"event": "ready", "port": port})

    AnnouncingServer(config).run(sockets=[sock])
    return 0


def cmd_device(_: argparse.Namespace) -> int:
    from .core.device import detect_device

    _emit(dict(detect_device()))
    return 0


def cmd_selftest(_: argparse.Namespace) -> int:
    """Import the whole separation stack (catches modules a frozen build is missing)."""
    import importlib

    modules = [
        "torch",
        "onnxruntime",
        "librosa",
        "soundfile",
        "mutagen",
        "requests",
        "audio_separator.separator",
        "audio_separator.separator.architectures.mdx_separator",
        "audio_separator.separator.architectures.mdxc_separator",
        "audio_separator.separator.architectures.demucs_separator",
        "audio_separator.separator.uvr_lib_v5.demucs.apply",
        "set_pronto.jobs.handlers.import_audio",
        "set_pronto.jobs.handlers.model_download",
        "set_pronto.jobs.handlers.separate",
        "set_pronto.jobs.handlers.render",
        "set_pronto.jobs.handlers.analyze",
        "set_pronto.jobs.handlers.export",
        "set_pronto.jobs.handlers.leadsheet",
        "set_pronto.leadsheet.chordnet",
        "set_pronto.leadsheet.basicpitch",
        "onnxruntime",
        "pyloudnorm",
    ]
    failed = {}
    for name in modules:
        try:
            importlib.import_module(name)
        except Exception as exc:  # report everything, not just the first failure
            failed[name] = f"{type(exc).__name__}: {exc}"
    from importlib import resources

    for data in ("models.json", "model-data.json", "model-checksums.json"):
        try:
            resources.files("audio_separator").joinpath(data).read_text("utf-8")
        except Exception as exc:
            failed[f"audio_separator/{data}"] = str(exc)
    from .separation.registry import load_registry

    try:
        load_registry()
    except Exception as exc:
        failed["registry.yaml"] = str(exc)
    # librosa's beat tracker compiles code at run time (numba): exercise it, not just the import.
    try:
        import librosa
        import numpy as np

        clicks = librosa.clicks(times=np.arange(0, 4, 0.5), sr=22050, length=22050 * 4)
        librosa.beat.beat_track(y=clicks.astype(np.float32), sr=22050, units="time")
    except Exception as exc:
        failed["librosa.beat"] = f"{type(exc).__name__}: {exc}"
    # Lead sheets: librosa's hybrid CQT and the chord network (random weights) on a short signal.
    try:
        import numpy as np
        import torch

        from .leadsheet import chordnet

        tone = np.sin(2 * np.pi * 440 * np.arange(22050) / 22050).astype(np.float32)
        spec = chordnet.cqt(tone)
        torch.manual_seed(0)
        net = chordnet._build_network()().eval()
        chordnet.decode(chordnet.network_outputs(spec, net))
    except Exception as exc:
        failed["leadsheet.chordnet"] = f"{type(exc).__name__}: {exc}"
    # Solo notes: the note-picking step on made-up activations (the model itself is a download).
    try:
        import numpy as np

        from .leadsheet import basicpitch

        frames = np.zeros((200, 88), np.float32)
        onsets = np.zeros((200, 88), np.float32)
        frames[20:120, 39] = 0.9
        onsets[20:22, 39] = 0.9
        if not basicpitch.notes_from_activations(frames, onsets):
            raise RuntimeError("no notes")
    except Exception as exc:
        failed["leadsheet.basicpitch"] = f"{type(exc).__name__}: {exc}"
    # Normalization runs pyloudnorm, scipy resampling and a numba-compiled limiter: exercise it.
    try:
        import numpy as np

        from .audio.loudness import normalize

        rng = np.random.default_rng(0)
        normalize((0.05 * rng.standard_normal((44100 * 2, 2))).astype(np.float32), 44100)
    except Exception as exc:
        failed["loudness.normalize"] = f"{type(exc).__name__}: {exc}"
    _emit({"event": "selftest", "ok": not failed, "failed": failed})
    return 0 if not failed else 1


def cmd_openapi(_: argparse.Namespace) -> int:
    from .api.app import create_app
    from .core.paths import AppPaths

    # Schema generation never runs the lifespan, so these paths are never touched.
    dummy = AppPaths(library=Path("."), cache=Path("."), logs=Path("."))
    sys.stdout.write(json.dumps(create_app(dummy, "unused").openapi(), indent=2) + "\n")
    return 0


def cmd_run_job(args: argparse.Namespace) -> int:
    from .jobs.runner import run_job

    return run_job(args.job_id)


def main(argv: list[str] | None = None) -> int:
    # Needed by PyInstaller when any library uses multiprocessing.
    import multiprocessing

    multiprocessing.freeze_support()

    parser = argparse.ArgumentParser(prog="set-pronto-backend")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="run the HTTP API")
    p_serve.add_argument("--port", type=int, default=0, help="0 = pick a free port")
    p_serve.add_argument("--token", default=None, help="auth token (or SET_PRONTO_TOKEN)")
    p_serve.add_argument("--watch-stdin", action="store_true", help="exit when stdin closes")
    p_serve.set_defaults(func=cmd_serve)

    p_device = sub.add_parser("device", help="print compute device info as JSON")
    p_device.set_defaults(func=cmd_device)

    p_selftest = sub.add_parser("selftest", help="check that all processing modules load")
    p_selftest.set_defaults(func=cmd_selftest)

    p_openapi = sub.add_parser("openapi", help="print the OpenAPI schema")
    p_openapi.set_defaults(func=cmd_openapi)

    p_job = sub.add_parser("run-job", help="run a single job")
    p_job.add_argument("job_id")
    p_job.set_defaults(func=cmd_run_job)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

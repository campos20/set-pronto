"""Models on disk: install status, resumable verified downloads, deletion.

All files live flat in one folder because audio-separator looks up models and their metadata there.
A file counts as installed when it exists with the expected size; downloads are verified by SHA-256
before being renamed into place, so a present file is a verified file.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests

from ..core.errors import AppError
from .registry import ModelFile, ModelSpec, Registry

log = logging.getLogger(__name__)

CHUNK = 1024 * 1024
TIMEOUT_S = 30


@dataclass(frozen=True)
class ModelStatus:
    installed: bool
    size_on_disk: int


class ModelStore:
    def __init__(self, models_dir: Path, registry: Registry) -> None:
        self.dir = models_dir
        self.registry = registry

    def _path(self, f: ModelFile) -> Path:
        return self.dir / f.name

    def _present(self, f: ModelFile) -> bool:
        p = self._path(f)
        return p.is_file() and p.stat().st_size == f.size

    def files_for(self, model: ModelSpec) -> list[ModelFile]:
        return [*self.registry.shared_for(model), *model.files]

    def status(self, model: ModelSpec) -> ModelStatus:
        own = sum(self._path(f).stat().st_size for f in model.files if self._present(f))
        installed = all(self._present(f) for f in self.files_for(model))
        return ModelStatus(installed=installed, size_on_disk=own)

    def missing_bytes(self, model: ModelSpec) -> int:
        return sum(f.size for f in self.files_for(model) if not self._present(f))

    def install(self, model: ModelSpec, progress: Callable[[float], None] | None = None) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        todo = [f for f in self.files_for(model) if not self._present(f)]
        total = sum(f.size for f in todo) or 1
        shared = self.registry.shared_for(model)
        done_before = 0
        for f in todo:
            base = done_before

            def file_progress(n: int, base: int = base) -> None:
                if progress:
                    progress(min((base + n) / total, 1.0))

            if f in shared:
                self._download_shared(f, file_progress)
            else:
                self._download(f, file_progress, self._part(f))
            done_before += f.size
        if progress:
            progress(1.0)

    def _part(self, f: ModelFile) -> Path:
        return self.dir / f"{f.name}.part"

    def _download_shared(self, f: ModelFile, progress: Callable[[int], None]) -> None:
        """Files several models need. Two models may be downloading at once (one process each), so
        each download writes its own partial file; they are small, so there is nothing to resume."""
        part = self.dir / f"{f.name}.{uuid.uuid4().hex}.part"
        try:
            self._download(f, progress, part)
        except PermissionError:
            # Windows refuses to replace a file in use: fine if the other download finished it.
            if not self._present(f):
                raise
        finally:
            part.unlink(missing_ok=True)

    def _download(self, f: ModelFile, progress: Callable[[int], None], part: Path) -> None:
        offset = part.stat().st_size if part.exists() else 0
        if offset > f.size:
            part.unlink()
            offset = 0
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        log.info("Downloading %s (resume at %d)", f.download_url, offset)
        try:
            with requests.get(
                f.download_url, headers=headers, stream=True, timeout=TIMEOUT_S
            ) as resp:
                if resp.status_code == 416 and offset == f.size:
                    pass  # already complete; verify below
                elif resp.status_code not in (200, 206):
                    raise AppError("model_download_failed", f"HTTP {resp.status_code}")
                else:
                    if resp.status_code == 200:
                        offset = 0  # server ignored the range: start over
                    with part.open("ab" if offset else "wb") as out:
                        written = offset
                        for chunk in resp.iter_content(CHUNK):
                            out.write(chunk)
                            written += len(chunk)
                            progress(written)
        except requests.RequestException as exc:
            raise AppError("network_error", str(exc)) from exc

        digest = hashlib.sha256()
        with part.open("rb") as fh:
            while block := fh.read(CHUNK):
                digest.update(block)
        if digest.hexdigest() != f.sha256:
            part.unlink(missing_ok=True)
            raise AppError("model_checksum_mismatch", f"{f.name}: got {digest.hexdigest()}")
        part.replace(self._path(f))

    def delete(self, model: ModelSpec) -> None:
        for f in model.files:
            self._path(f).unlink(missing_ok=True)
            self._part(f).unlink(missing_ok=True)
        # Shared metadata goes too once no model of that engine is left.
        others = [
            m
            for m in self.registry.models
            if m.id != model.id and m.engine == model.engine and self.status(m).installed
        ]
        if not others:
            for f in self.registry.shared_for(model):
                self._path(f).unlink(missing_ok=True)

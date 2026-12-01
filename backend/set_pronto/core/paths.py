"""Filesystem locations. Each can be overridden by an environment variable (Electron sets them)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import platformdirs

APP_NAME = "Set Pronto"


@dataclass(frozen=True)
class AppPaths:
    library: Path  # audio + database (shown to the user via "Open songs folder")
    cache: Path  # models and other re-downloadable data
    logs: Path

    @property
    def database(self) -> Path:
        return self.library / "library.sqlite3"

    @property
    def models(self) -> Path:
        return self.cache / "models"

    # Library layout (content-addressed; see docs/ARCHITECTURE.md §2)
    def source_file(self, sha256: str, ext: str) -> Path:
        return self.library / "sources" / f"{sha256}{ext}"

    def stems_dir(self, key: str) -> Path:
        return self.library / "stems" / key

    def peaks_file(self, name: str) -> Path:
        return self.library / "peaks" / f"{name}.json"

    def ensure(self) -> AppPaths:
        for p in (self.library, self.cache, self.models, self.logs):
            p.mkdir(parents=True, exist_ok=True)
        return self


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else default


def resolve_paths() -> AppPaths:
    # The library defaults to the app-data folder, not ~/Documents: on macOS, Documents is
    # privacy-protected (TCC), so opening it blocks on a permission prompt, and ad-hoc signed
    # builds would be asked again after every update. See docs/ARCHITECTURE.md (Storage).
    return AppPaths(
        library=_env_path(
            "SET_PRONTO_LIBRARY_DIR",
            Path(platformdirs.user_data_dir(APP_NAME, appauthor=False)) / "library",
        ),
        cache=_env_path(
            "SET_PRONTO_CACHE_DIR", Path(platformdirs.user_cache_dir(APP_NAME, appauthor=False))
        ),
        logs=_env_path(
            "SET_PRONTO_LOG_DIR", Path(platformdirs.user_log_dir(APP_NAME, appauthor=False))
        ),
    )

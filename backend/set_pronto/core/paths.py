"""Filesystem locations. Each can be overridden by an environment variable (Electron sets them)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import platformdirs

APP_NAME = "Set Pronto"
APP_SLUG = "set-pronto"


@dataclass(frozen=True)
class AppPaths:
    library: Path  # user-visible: audio + database
    cache: Path  # models and other re-downloadable data
    logs: Path

    @property
    def database(self) -> Path:
        return self.library / "library.sqlite3"

    @property
    def models(self) -> Path:
        return self.cache / "models"

    def ensure(self) -> AppPaths:
        for p in (self.library, self.cache, self.models, self.logs):
            p.mkdir(parents=True, exist_ok=True)
        return self


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else default


def resolve_paths() -> AppPaths:
    return AppPaths(
        library=_env_path(
            "SET_PRONTO_LIBRARY_DIR", Path(platformdirs.user_documents_dir()) / APP_NAME
        ),
        cache=_env_path(
            "SET_PRONTO_CACHE_DIR", Path(platformdirs.user_cache_dir(APP_SLUG, appauthor=False))
        ),
        logs=_env_path(
            "SET_PRONTO_LOG_DIR", Path(platformdirs.user_log_dir(APP_SLUG, appauthor=False))
        ),
    )

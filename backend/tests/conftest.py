from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from set_pronto.api.app import TOKEN_HEADER, create_app
from set_pronto.core.paths import AppPaths

TOKEN = "test-token"


@pytest.fixture
def paths(tmp_path) -> AppPaths:
    return AppPaths(library=tmp_path / "lib", cache=tmp_path / "cache", logs=tmp_path / "logs")


@pytest.fixture
def client(paths):
    fake_device = lambda: {  # noqa: E731
        "device": "mps",
        "name": "Apple GPU",
        "torch_version": "x",
        "error": None,
    }
    app = create_app(paths, TOKEN, device_probe=fake_device)
    with TestClient(app, headers={TOKEN_HEADER: TOKEN}) as c:
        yield c

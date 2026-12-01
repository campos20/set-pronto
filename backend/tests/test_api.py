import time

from fastapi.testclient import TestClient

from set_pronto.api.app import TOKEN_HEADER


def test_health_is_public(client):
    r = client.get("/health", headers={TOKEN_HEADER: ""})
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_requires_token(client: TestClient):
    r = client.get("/system/info", headers={TOKEN_HEADER: "wrong"})
    assert r.status_code == 401
    assert r.json() == {"error_code": "unauthorized"}


def test_token_in_query_string(client: TestClient):
    r = client.get("/system/info?token=test-token", headers={TOKEN_HEADER: ""})
    assert r.status_code == 200


def test_system_info_reports_device_and_creates_library(client: TestClient, paths):
    for _ in range(50):
        info = client.get("/system/info").json()
        if info["device"]["status"] == "ready":
            break
        time.sleep(0.02)
    assert info["device"] == {
        "status": "ready",
        "kind": "mps",
        "name": "Apple GPU",
        "torch_version": "x",
        "error": None,
    }
    assert info["schema_version"] >= 1
    assert paths.database.exists()


def test_cors_allows_file_origin(client: TestClient):
    r = client.options(
        "/system/info",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": TOKEN_HEADER,
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "null"

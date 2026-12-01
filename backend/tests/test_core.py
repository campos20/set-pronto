import json
import os
import subprocess
import sys

import pytest

from set_pronto.core import db
from set_pronto.core.paths import resolve_paths
from set_pronto.core.selfcmd import self_command

EXPECTED_TABLES = {
    "sources",
    "songs",
    "separations",
    "renders",
    "setlists",
    "setlist_items",
    "jobs",
    "installed_models",
    "settings",
}


def test_migrate_creates_schema_and_is_idempotent(tmp_path):
    conn = db.connect(tmp_path / "x.sqlite3")
    v = db.migrate(conn)
    assert v >= 1
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables >= EXPECTED_TABLES
    assert db.migrate(conn) == v


def test_refuses_newer_schema(tmp_path):
    conn = db.connect(tmp_path / "x.sqlite3")
    conn.execute("PRAGMA user_version = 999")
    with pytest.raises(RuntimeError, match="newer"):
        db.migrate(conn)


def test_paths_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("SET_PRONTO_LIBRARY_DIR", str(tmp_path / "L"))
    monkeypatch.setenv("SET_PRONTO_CACHE_DIR", str(tmp_path / "C"))
    monkeypatch.setenv("SET_PRONTO_LOG_DIR", str(tmp_path / "G"))
    p = resolve_paths().ensure()
    assert p.database == tmp_path / "L" / "library.sqlite3"
    assert p.models.is_dir()
    assert p.logs.is_dir()


def test_self_command_from_source():
    assert self_command("device")[:3] == [sys.executable, "-m", "set_pronto.cli"]


def test_serve_announces_port_and_exits_when_stdin_closes(tmp_path, monkeypatch):
    env = {
        **os.environ,
        "SET_PRONTO_LIBRARY_DIR": str(tmp_path / "L"),
        "SET_PRONTO_CACHE_DIR": str(tmp_path / "C"),
        "SET_PRONTO_LOG_DIR": str(tmp_path / "G"),
    }
    proc = subprocess.Popen(
        self_command("serve", "--token", "t", "--watch-stdin"),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=env,
    )
    try:
        line = proc.stdout.readline()
        event = json.loads(line)
        assert event["event"] == "ready" and event["port"] > 0

        import httpx

        assert httpx.get(f"http://127.0.0.1:{event['port']}/health").json()["status"] == "ok"
        proc.stdin.close()
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.kill()

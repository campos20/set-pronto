"""SQLite access with numbered SQL migrations tracked by PRAGMA user_version."""

from __future__ import annotations

import contextlib
import logging
import re
import sqlite3
from importlib import resources
from pathlib import Path

log = logging.getLogger(__name__)

_MIGRATION_RE = re.compile(r"^(\d{4})_.+\.sql$")


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _migrations() -> list[tuple[int, str, str]]:
    found = []
    for entry in resources.files("set_pronto.core.migrations").iterdir():
        m = _MIGRATION_RE.match(entry.name)
        if m:
            found.append((int(m.group(1)), entry.name, entry.read_text(encoding="utf-8")))
    found.sort()
    for expected, (number, name, _) in enumerate(found, start=1):
        if number != expected:
            raise RuntimeError(f"Migration numbering gap at {name}")
    return found


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations, each in its own transaction. Returns the resulting version."""
    current = schema_version(conn)
    migrations = _migrations()
    latest = migrations[-1][0] if migrations else 0
    if current > latest:
        raise RuntimeError(
            f"Database schema v{current} is newer than this app (v{latest}). Update Set Pronto."
        )
    # Table rebuilds (SQLite cannot alter a CHECK constraint) drop the old table; with foreign keys
    # on, that would cascade-delete the rows referencing it. Keys are checked before each commit.
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        for number, name, sql in migrations:
            if number <= current:
                continue
            log.info("Applying migration %s", name)
            try:
                conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};")
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise RuntimeError(f"Migration {name} broke foreign keys: {broken[:5]}")
                conn.execute("COMMIT")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")
    return schema_version(conn)


class Database:
    """One SQLite connection per thread (WAL lets them read and write concurrently)."""

    def __init__(self, path: Path) -> None:
        import threading

        self.path = path
        self._local = threading.local()
        self._all: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = connect(self.path)
            self._local.conn = c
            with self._lock:
                self._all.append(c)
        return c

    def close(self) -> None:
        with self._lock:
            for c in self._all:
                with contextlib.suppress(Exception):
                    c.close()
            self._all.clear()

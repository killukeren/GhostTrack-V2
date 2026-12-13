"""SQLite-backed response cache.

Purpose: avoid hitting the same site repeatedly within a session, and keep
`selftest` from flooding providers.

Stored per entry: status, final url, headers, and the (possibly truncated) body.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from . import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS responses (
    key        TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    payload    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_created ON responses(created_at);
"""


class Cache:
    def __init__(self, path: Path | None = None, ttl: int | None = None) -> None:
        self.path = Path(path or config.CACHE_PATH)
        self.ttl = config.CACHE_TTL if ttl is None else ttl
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        if config.CACHE_ENABLED:
            self._open()

    def _open(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.executescript(_SCHEMA)
            self._conn.commit()
        except sqlite3.Error:
            self._conn = None

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @staticmethod
    def make_key(method: str, url: str, extra: Any = None) -> str:
        raw = f"{method.upper()}|{url}|{json.dumps(extra, sort_keys=True, default=str)}"
        return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()

    def get(self, key: str) -> dict[str, Any] | None:
        if self._conn is None:
            return None
        with self._lock:
            cur = self._conn.execute(
                "SELECT created_at, payload FROM responses WHERE key = ?", (key,)
            )
            row = cur.fetchone()
        if not row:
            return None
        created_at, payload = row
        if self.ttl > 0 and (time.time() - created_at) > self.ttl:
            return None
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            return None

    def set(self, key: str, payload: dict[str, Any]) -> None:
        if self._conn is None:
            return
        body = json.dumps(payload, default=str)
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT OR REPLACE INTO responses (key, created_at, payload) "
                    "VALUES (?, ?, ?)",
                    (key, time.time(), body),
                )
                self._conn.commit()
            except sqlite3.Error:
                pass

    def purge(self) -> int:
        if self._conn is None:
            return 0
        with self._lock:
            cur = self._conn.execute("DELETE FROM responses")
            self._conn.commit()
            return cur.rowcount

    def stats(self) -> dict[str, Any]:
        if self._conn is None:
            return {"enabled": False}
        with self._lock:
            cur = self._conn.execute("SELECT COUNT(*), MIN(created_at) FROM responses")
            count, oldest = cur.fetchone()
        return {
            "enabled": True,
            "path": str(self.path),
            "entries": count or 0,
            "ttl_seconds": self.ttl,
            "oldest_age_seconds": int(time.time() - oldest) if oldest else 0,
        }

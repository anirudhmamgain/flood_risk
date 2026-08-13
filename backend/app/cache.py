"""
Tiny async TTL cache backed by SQLite so we don't hammer weather / river /
soil-moisture APIs when many users query nearby pincodes, and so the batch
heatmap precompute job can resume without re-fetching everything.
"""
from __future__ import annotations

import json
import time

import aiosqlite

from app.config import get_settings

_INIT_SQL = """
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    expires_at REAL NOT NULL
);
"""


class TTLCache:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._ready = False

    async def _ensure_ready(self):
        if self._ready:
            return
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(_INIT_SQL)
            await db.commit()
        self._ready = True

    async def get(self, key: str):
        await self._ensure_ready()
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT value, expires_at FROM cache WHERE key = ?", (key,))
            row = await cur.fetchone()
            if not row:
                return None
            value, expires_at = row
            if expires_at < time.time():
                return None
            return json.loads(value)

    async def set(self, key: str, value, ttl_seconds: int):
        await self._ensure_ready()
        expires_at = time.time() + ttl_seconds
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO cache (key, value, expires_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, expires_at=excluded.expires_at",
                (key, json.dumps(value), expires_at),
            )
            await db.commit()


_cache_instance: TTLCache | None = None


def get_cache() -> TTLCache:
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = TTLCache(get_settings().cache_db_path)
    return _cache_instance

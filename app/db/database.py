"""
SQLite database layer using aiosqlite.

Provides a simple connection manager plus schema initialization.
Keeps queries centralized so the rest of the app doesn't touch SQL directly.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

import aiosqlite

from app.core.config import settings

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id     INTEGER PRIMARY KEY,
    username    TEXT,
    first_name  TEXT,
    last_name   TEXT,
    is_admin    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS uploaded_files (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    file_id       TEXT NOT NULL,
    file_unique_id TEXT NOT NULL,
    file_name     TEXT,
    file_type     TEXT NOT NULL,
    mime_type     TEXT,
    file_size     INTEGER,
    local_path    TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (user_id)
);

CREATE INDEX IF NOT EXISTS idx_uploaded_files_user_id ON uploaded_files (user_id);
"""


class Database:
    """Thin async wrapper around a single SQLite database file."""

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path or str(settings.database_full_path)

    async def init(self) -> None:
        """Create tables if they don't exist yet. Call once at startup."""
        settings.database_full_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._db_path) as db:
            await db.executescript(SCHEMA)
            await db.commit()
        logger.info("Database initialized at %s", self._db_path)

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        db = await aiosqlite.connect(self._db_path)
        db.row_factory = aiosqlite.Row
        try:
            yield db
        finally:
            await db.close()

    # ---------------------------------------------------------------- users
    async def upsert_user(
        self,
        user_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        is_admin: bool = False,
    ) -> None:
        async with self.connect() as db:
            await db.execute(
                """
                INSERT INTO users (user_id, username, first_name, last_name, is_admin)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    first_name = excluded.first_name,
                    last_name = excluded.last_name,
                    last_seen = datetime('now')
                """,
                (user_id, username, first_name, last_name, int(is_admin)),
            )
            await db.commit()

    async def get_user(self, user_id: int) -> aiosqlite.Row | None:
        async with self.connect() as db:
            cursor = await db.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            )
            return await cursor.fetchone()

    async def count_users(self) -> int:
        async with self.connect() as db:
            cursor = await db.execute("SELECT COUNT(*) AS cnt FROM users")
            row = await cursor.fetchone()
            return row["cnt"] if row else 0

    # --------------------------------------------------------- uploaded files
    async def save_uploaded_file(
        self,
        user_id: int,
        file_id: str,
        file_unique_id: str,
        file_name: str | None,
        file_type: str,
        mime_type: str | None,
        file_size: int | None,
        local_path: str | None,
    ) -> int:
        async with self.connect() as db:
            cursor = await db.execute(
                """
                INSERT INTO uploaded_files
                    (user_id, file_id, file_unique_id, file_name, file_type,
                     mime_type, file_size, local_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    file_id,
                    file_unique_id,
                    file_name,
                    file_type,
                    mime_type,
                    file_size,
                    local_path,
                ),
            )
            await db.commit()
            return cursor.lastrowid or 0

    async def get_user_files(self, user_id: int, limit: int = 10) -> list[aiosqlite.Row]:
        async with self.connect() as db:
            cursor = await db.execute(
                """
                SELECT * FROM uploaded_files
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (user_id, limit),
            )
            return list(await cursor.fetchall())


# Module-level singleton used across the app
db = Database()

"""Async SQLite persistence layer for Steam Tracker.

Schema:
  profiles            -- latest known profile snapshot per steamid
  profile_history     -- append-only profile field changes
  status_events       -- append-only personastate transitions
  game_sessions       -- recorded play sessions (closed when game ends)
  fetch_log           -- one row per polling cycle (for diagnostics)
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite

from .models import (
    GameSession,
    ProfileChangeEvent,
    SteamProfile,
    StatusEvent,
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    steamid TEXT PRIMARY KEY,
    snapshot_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profile_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    field_name TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_profile_history_steamid
    ON profile_history(steamid, occurred_at DESC);

CREATE TABLE IF NOT EXISTS status_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    old_state INTEGER NOT NULL,
    new_state INTEGER NOT NULL,
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_status_events_steamid
    ON status_events(steamid, occurred_at DESC);

CREATE TABLE IF NOT EXISTS game_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    game_name TEXT NOT NULL,
    game_id TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_seconds INTEGER
);
CREATE INDEX IF NOT EXISTS idx_game_sessions_steamid
    ON game_sessions(steamid, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_game_sessions_open
    ON game_sessions(steamid, ended_at) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    targets INTEGER NOT NULL,
    received INTEGER NOT NULL,
    error TEXT
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.path)
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[Database]:
        await self.connect()
        try:
            yield self
        finally:
            await self.close()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call .connect() first.")
        return self._conn

    # ----------------------------- Profiles ------------------------------- #

    async def get_profile(self, steamid: str) -> SteamProfile | None:
        async with self.conn.execute(
            "SELECT snapshot_json FROM profiles WHERE steamid = ?", (steamid,)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return None
        data = json.loads(row[0])
        return SteamProfile(**data)

    async def upsert_profile(self, profile: SteamProfile) -> None:
        from dataclasses import asdict

        snapshot = json.dumps(asdict(profile), ensure_ascii=False)
        await self.conn.execute(
            """
            INSERT INTO profiles (steamid, snapshot_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(steamid) DO UPDATE SET
                snapshot_json = excluded.snapshot_json,
                updated_at = excluded.updated_at
            """,
            (profile.steamid, snapshot, _now_iso()),
        )
        await self.conn.commit()

    # ------------------------- Profile history ---------------------------- #

    async def insert_profile_changes(self, events: list[ProfileChangeEvent]) -> None:
        if not events:
            return
        await self.conn.executemany(
            """
            INSERT INTO profile_history (steamid, field_name, old_value, new_value, occurred_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [e.to_row() for e in events],
        )
        await self.conn.commit()

    # ------------------------- Status events ------------------------------ #

    async def insert_status_event(self, event: StatusEvent) -> None:
        await self.conn.execute(
            """
            INSERT INTO status_events (steamid, old_state, new_state, occurred_at)
            VALUES (?, ?, ?, ?)
            """,
            event.to_row(),
        )
        await self.conn.commit()

    # ------------------------- Game sessions ------------------------------ #

    async def open_session(self, session: GameSession) -> int:
        cursor = await self.conn.execute(
            """
            INSERT INTO game_sessions (steamid, game_name, game_id, started_at, ended_at, duration_seconds)
            VALUES (?, ?, ?, ?, NULL, NULL)
            """,
            (
                session.steamid,
                session.game_name,
                session.game_id,
                session.started_at.isoformat(),
            ),
        )
        await self.conn.commit()
        return cursor.lastrowid or 0

    async def close_session(self, steamid: str, ended_at: datetime) -> GameSession | None:
        async with self.conn.execute(
            """
            SELECT id, game_name, game_id, started_at
            FROM game_sessions
            WHERE steamid = ? AND ended_at IS NULL
            ORDER BY started_at DESC LIMIT 1
            """,
            (steamid,),
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return None
        sid_pk, name, gid, started_at_str = row
        started_at = datetime.fromisoformat(started_at_str)
        duration = int((ended_at - started_at).total_seconds())
        await self.conn.execute(
            "UPDATE game_sessions SET ended_at = ?, duration_seconds = ? WHERE id = ?",
            (ended_at.isoformat(), duration, sid_pk),
        )
        await self.conn.commit()
        return GameSession(
            steamid=steamid,
            game_name=name,
            game_id=gid,
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=duration,
        )

    async def get_open_session(self, steamid: str) -> GameSession | None:
        async with self.conn.execute(
            """
            SELECT game_name, game_id, started_at FROM game_sessions
            WHERE steamid = ? AND ended_at IS NULL
            ORDER BY started_at DESC LIMIT 1
            """,
            (steamid,),
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return None
        return GameSession(
            steamid=steamid,
            game_name=row[0],
            game_id=row[1],
            started_at=datetime.fromisoformat(row[2]),
        )

    # --------------------------- Fetch log -------------------------------- #

    async def log_fetch(self, targets: int, received: int, error: str | None) -> None:
        await self.conn.execute(
            "INSERT INTO fetch_log (occurred_at, targets, received, error) VALUES (?, ?, ?, ?)",
            (_now_iso(), targets, received, error),
        )
        await self.conn.commit()

    # ----------------------------- Queries -------------------------------- #

    async def fetch_status_events(
        self, steamid: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        if steamid:
            sql = (
                "SELECT steamid, old_state, new_state, occurred_at "
                "FROM status_events WHERE steamid = ? "
                "ORDER BY occurred_at DESC LIMIT ?"
            )
            params: tuple = (steamid, limit)
        else:
            sql = (
                "SELECT steamid, old_state, new_state, occurred_at "
                "FROM status_events ORDER BY occurred_at DESC LIMIT ?"
            )
            params = (limit,)
        async with self.conn.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
        return [
            {"steamid": r[0], "old_state": r[1], "new_state": r[2], "occurred_at": r[3]}
            for r in rows
        ]

    async def fetch_sessions(
        self,
        steamid: str | None = None,
        only_closed: bool = True,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if steamid:
            clauses.append("steamid = ?")
            params.append(steamid)
        if only_closed:
            clauses.append("ended_at IS NOT NULL")
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = (
            "SELECT steamid, game_name, game_id, started_at, ended_at, duration_seconds "
            "FROM game_sessions" + where + " ORDER BY started_at DESC LIMIT ?"
        )
        params.append(limit)
        async with self.conn.execute(sql, tuple(params)) as cursor:
            rows = await cursor.fetchall()
        return [
            {
                "steamid": r[0],
                "game_name": r[1],
                "game_id": r[2],
                "started_at": r[3],
                "ended_at": r[4],
                "duration_seconds": r[5],
            }
            for r in rows
        ]

    async def fetch_profile_changes(
        self, steamid: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        if steamid:
            sql = (
                "SELECT steamid, field_name, old_value, new_value, occurred_at "
                "FROM profile_history WHERE steamid = ? "
                "ORDER BY occurred_at DESC LIMIT ?"
            )
            params: tuple = (steamid, limit)
        else:
            sql = (
                "SELECT steamid, field_name, old_value, new_value, occurred_at "
                "FROM profile_history ORDER BY occurred_at DESC LIMIT ?"
            )
            params = (limit,)
        async with self.conn.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
        return [
            {
                "steamid": r[0],
                "field_name": r[1],
                "old_value": r[2],
                "new_value": r[3],
                "occurred_at": r[4],
            }
            for r in rows
        ]

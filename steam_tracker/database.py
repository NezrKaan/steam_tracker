"""SQLite persistence.

Tables kept from v2 (same columns, ISO-8601 UTC timestamps):
  profiles, profile_history, status_events, game_sessions, fetch_log
Tables added in v3 (unix timestamps in seconds):
  presence        continuous intervals of identical (state, game, client) per target;
                  the union of a target's intervals is exactly the time it was observed
  events          notable changes from deep data (bans, level, friends, library, ...)
  snapshots       latest deep data per target and kind (JSON)
  playtime_log    library playtime samples, written only when playtime changes
  activity_points timestamps of past activity (achievement unlocks, last-played times)
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 3

_LEGACY_SCHEMA = """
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
CREATE INDEX IF NOT EXISTS idx_profile_history_steamid ON profile_history(steamid, occurred_at DESC);
CREATE TABLE IF NOT EXISTS status_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    old_state INTEGER NOT NULL,
    new_state INTEGER NOT NULL,
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_status_events_steamid ON status_events(steamid, occurred_at DESC);
CREATE TABLE IF NOT EXISTS game_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    game_name TEXT NOT NULL,
    game_id TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_seconds INTEGER
);
CREATE INDEX IF NOT EXISTS idx_game_sessions_steamid ON game_sessions(steamid, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_game_sessions_open ON game_sessions(steamid, ended_at) WHERE ended_at IS NULL;
CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    targets INTEGER NOT NULL,
    received INTEGER NOT NULL,
    error TEXT
);
"""

_V2_SCHEMA = """
CREATE TABLE IF NOT EXISTS presence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    state INTEGER NOT NULL,
    game_id TEXT,
    game_name TEXT,
    client TEXT,
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL,
    is_open INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_presence_steamid ON presence(steamid, started_at);
CREATE INDEX IF NOT EXISTS idx_presence_open ON presence(steamid) WHERE is_open = 1;
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    kind TEXT NOT NULL,
    occurred_at REAL NOT NULL,
    summary TEXT NOT NULL,
    data TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_steamid ON events(steamid, occurred_at DESC);
CREATE TABLE IF NOT EXISTS snapshots (
    steamid TEXT NOT NULL,
    kind TEXT NOT NULL,
    taken_at REAL NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (steamid, kind)
);
CREATE TABLE IF NOT EXISTS playtime_log (
    steamid TEXT NOT NULL,
    appid INTEGER NOT NULL,
    taken_at REAL NOT NULL,
    minutes INTEGER NOT NULL,
    PRIMARY KEY (steamid, appid, taken_at)
);
CREATE TABLE IF NOT EXISTS activity_points (
    steamid TEXT NOT NULL,
    source TEXT NOT NULL,
    ref TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (steamid, source, ref)
);
CREATE INDEX IF NOT EXISTS idx_activity_points ON activity_points(steamid, source, at);
"""

# v3: when the tracker itself was running, when each library was checked (to measure playtime
# deltas over a known window) and which lobby / game server a profile was seen in.
_V3_SCHEMA = """
CREATE TABLE IF NOT EXISTS tracker_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at REAL NOT NULL,
    last_beat REAL NOT NULL,
    ended_at REAL
);
CREATE TABLE IF NOT EXISTS library_checks (
    steamid TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (steamid, at)
);
CREATE TABLE IF NOT EXISTS lobby_sightings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steamid TEXT NOT NULL,
    lobby_id TEXT,
    server_id TEXT,
    game_id TEXT,
    game_name TEXT,
    first_seen REAL NOT NULL,
    last_seen REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lobby_sightings ON lobby_sightings(steamid, last_seen);
"""


def to_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def from_iso(value: str | None) -> float | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


@dataclass(frozen=True)
class PresenceRow:
    id: int
    steamid: str
    state: int
    game_id: str | None
    game_name: str | None
    client: str | None
    started_at: float
    ended_at: float
    is_open: bool

    @property
    def key(self) -> tuple[int, str | None, str | None]:
        return (self.state, self.game_id or self.game_name, self.client)

    @property
    def duration(self) -> float:
        return max(0.0, self.ended_at - self.started_at)


@dataclass(frozen=True)
class SessionRow:
    id: int
    steamid: str
    game_name: str
    game_id: str | None
    started_at: float
    ended_at: float | None
    duration: int | None
    start_observed: bool


class DatabaseError(RuntimeError):
    pass


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    # ------------------------------------------------------------------ #
    def connect(self) -> Database:
        if self._conn is not None:
            return self
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 10000")
        try:
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.DatabaseError:
            pass
        conn.execute("PRAGMA synchronous = NORMAL")
        self._conn = conn
        self._migrate()
        return self

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def __enter__(self) -> Database:
        return self.connect()

    def __exit__(self, *_: Any) -> None:
        self.close()

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise DatabaseError("Database is not connected")
        return self._conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self.conn
            try:
                conn.execute("BEGIN")
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def _query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(sql, tuple(params)).fetchall()

    def _write(self, sql: str, params: Iterable[Any] = ()) -> int:
        """Execute a write. Inside `transaction()` it joins it; otherwise autocommits."""
        with self._lock:
            conn = self.conn
            cursor = conn.execute(sql, tuple(params))
            if not conn.in_transaction:
                conn.commit()
            return cursor.lastrowid or 0

    # ------------------------------------------------------------------ #
    def _migrate(self) -> None:
        conn = self.conn
        conn.isolation_level = None  # explicit transactions only
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if version > SCHEMA_VERSION:
            raise DatabaseError(
                f"{self.path} was written by a newer Steam Tracker (schema {version}). Please upgrade."
            )
        if version == 0 and "profiles" in tables:
            version = 1  # v2.x database without a version stamp
        if version == SCHEMA_VERSION:
            return
        conn.execute("BEGIN")
        try:
            for statement in _split_sql(_LEGACY_SCHEMA + _V2_SCHEMA + _V3_SCHEMA):
                conn.execute(statement)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(game_sessions)")}
            if "start_observed" not in columns:
                conn.execute(
                    "ALTER TABLE game_sessions ADD COLUMN start_observed INTEGER NOT NULL DEFAULT 1"
                )
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    # ------------------------------------------------------------------ #
    # Profiles
    # ------------------------------------------------------------------ #
    def get_profile(self, steamid: str) -> tuple[dict[str, Any], float] | None:
        rows = self._query("SELECT snapshot_json, updated_at FROM profiles WHERE steamid = ?", (steamid,))
        if not rows:
            return None
        try:
            data = json.loads(rows[0]["snapshot_json"])
        except json.JSONDecodeError:
            return None
        return data, from_iso(rows[0]["updated_at"]) or 0.0

    def all_profiles(self) -> dict[str, tuple[dict[str, Any], float]]:
        result = {}
        for row in self._query("SELECT steamid, snapshot_json, updated_at FROM profiles"):
            try:
                result[row["steamid"]] = (json.loads(row["snapshot_json"]), from_iso(row["updated_at"]) or 0.0)
            except json.JSONDecodeError:
                continue
        return result

    def upsert_profile(self, steamid: str, data: dict[str, Any], at: float) -> None:
        self._write(
            """INSERT INTO profiles (steamid, snapshot_json, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(steamid) DO UPDATE SET snapshot_json = excluded.snapshot_json,
                                                  updated_at = excluded.updated_at""",
            (steamid, json.dumps(data, ensure_ascii=False), to_iso(at)),
        )

    # ------------------------------------------------------------------ #
    # Presence intervals
    # ------------------------------------------------------------------ #
    def open_presence(
        self,
        steamid: str,
        state: int,
        game_id: str | None,
        game_name: str | None,
        client: str | None,
        at: float,
    ) -> int:
        return self._write(
            """INSERT INTO presence (steamid, state, game_id, game_name, client, started_at, ended_at, is_open)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (steamid, state, game_id, game_name, client, at, at),
        )

    def touch_presence(self, presence_id: int, at: float) -> None:
        self._write("UPDATE presence SET ended_at = MAX(ended_at, ?) WHERE id = ?", (at, presence_id))

    def close_presence(self, presence_id: int, at: float) -> None:
        self._write(
            "UPDATE presence SET ended_at = MAX(started_at, ?), is_open = 0 WHERE id = ?",
            (at, presence_id),
        )

    def open_presence_row(self, steamid: str) -> PresenceRow | None:
        rows = self._query(
            "SELECT * FROM presence WHERE steamid = ? AND is_open = 1 ORDER BY started_at DESC",
            (steamid,),
        )
        if not rows:
            return None
        # Defensive: only one interval may be open per target.
        for extra in rows[1:]:
            self._write("UPDATE presence SET is_open = 0 WHERE id = ?", (extra["id"],))
        return _presence(rows[0])

    def close_open_presence_except(self, keep: Iterable[str]) -> int:
        keep = list(keep)
        placeholders = ",".join("?" for _ in keep) or "''"
        with self._lock:
            cursor = self.conn.execute(
                f"UPDATE presence SET is_open = 0 WHERE is_open = 1 AND steamid NOT IN ({placeholders})",
                keep,
            )
            return cursor.rowcount

    def presence(
        self, steamid: str, since: float | None = None, until: float | None = None
    ) -> list[PresenceRow]:
        sql = "SELECT * FROM presence WHERE steamid = ?"
        params: list[Any] = [steamid]
        if since is not None:
            sql += " AND ended_at >= ?"
            params.append(since)
        if until is not None:
            sql += " AND started_at <= ?"
            params.append(until)
        sql += " ORDER BY started_at"
        return [_presence(r) for r in self._query(sql, params)]

    def presence_bounds(self, steamid: str) -> tuple[float, float] | None:
        rows = self._query(
            "SELECT MIN(started_at) AS lo, MAX(ended_at) AS hi FROM presence WHERE steamid = ?", (steamid,)
        )
        if not rows or rows[0]["lo"] is None:
            return None
        return float(rows[0]["lo"]), float(rows[0]["hi"])

    def last_online_at(self, steamid: str) -> float | None:
        rows = self._query(
            "SELECT MAX(ended_at) AS t FROM presence WHERE steamid = ? AND state != 0", (steamid,)
        )
        return float(rows[0]["t"]) if rows and rows[0]["t"] is not None else None

    # ------------------------------------------------------------------ #
    # Status events (legacy table)
    # ------------------------------------------------------------------ #
    def insert_status_event(self, steamid: str, old_state: int, new_state: int, at: float) -> None:
        self._write(
            "INSERT INTO status_events (steamid, old_state, new_state, occurred_at) VALUES (?, ?, ?, ?)",
            (steamid, old_state, new_state, to_iso(at)),
        )

    def last_status_event(self, steamid: str) -> tuple[int, int, float] | None:
        rows = self._query(
            "SELECT old_state, new_state, occurred_at FROM status_events WHERE steamid = ? "
            "ORDER BY occurred_at DESC LIMIT 1",
            (steamid,),
        )
        if not rows:
            return None
        return rows[0]["old_state"], rows[0]["new_state"], from_iso(rows[0]["occurred_at"]) or 0.0

    def status_events(self, steamid: str | None = None, limit: int = 1000) -> list[dict[str, Any]]:
        sql = "SELECT steamid, old_state, new_state, occurred_at FROM status_events"
        params: list[Any] = []
        if steamid:
            sql += " WHERE steamid = ?"
            params.append(steamid)
        sql += " ORDER BY occurred_at DESC LIMIT ?"
        params.append(limit)
        return [
            {
                "steamid": r["steamid"],
                "old_state": r["old_state"],
                "new_state": r["new_state"],
                "at": from_iso(r["occurred_at"]) or 0.0,
            }
            for r in self._query(sql, params)
        ]

    # ------------------------------------------------------------------ #
    # Game sessions (legacy table + start_observed)
    # ------------------------------------------------------------------ #
    def open_session(
        self, steamid: str, game_name: str, game_id: str | None, at: float, start_observed: bool
    ) -> int:
        return self._write(
            """INSERT INTO game_sessions (steamid, game_name, game_id, started_at, ended_at,
                                          duration_seconds, start_observed)
               VALUES (?, ?, ?, ?, NULL, NULL, ?)""",
            (steamid, game_name, game_id, to_iso(at), 1 if start_observed else 0),
        )

    def open_session_row(self, steamid: str) -> SessionRow | None:
        rows = self._query(
            "SELECT * FROM game_sessions WHERE steamid = ? AND ended_at IS NULL ORDER BY started_at DESC",
            (steamid,),
        )
        return _session(rows[0]) if rows else None

    def close_session(self, session_id: int, at: float) -> SessionRow | None:
        rows = self._query("SELECT * FROM game_sessions WHERE id = ?", (session_id,))
        if not rows:
            return None
        started = from_iso(rows[0]["started_at"]) or at
        end = max(at, started)
        duration = int(round(end - started))
        self._write(
            "UPDATE game_sessions SET ended_at = ?, duration_seconds = ? WHERE id = ?",
            (to_iso(end), duration, session_id),
        )
        refreshed = self._query("SELECT * FROM game_sessions WHERE id = ?", (session_id,))
        return _session(refreshed[0]) if refreshed else None

    def close_all_open_sessions(self, steamid: str, at: float) -> list[SessionRow]:
        closed = []
        for row in self._query(
            "SELECT id FROM game_sessions WHERE steamid = ? AND ended_at IS NULL", (steamid,)
        ):
            session = self.close_session(row["id"], at)
            if session:
                closed.append(session)
        return closed

    def sessions(
        self, steamid: str | None = None, since: float | None = None, limit: int = 100_000
    ) -> list[SessionRow]:
        sql = "SELECT * FROM game_sessions WHERE 1=1"
        params: list[Any] = []
        if steamid:
            sql += " AND steamid = ?"
            params.append(steamid)
        if since is not None:
            sql += " AND started_at >= ?"
            params.append(to_iso(since))
        sql += " ORDER BY started_at DESC LIMIT ?"
        params.append(limit)
        return [_session(r) for r in self._query(sql, params)]

    # ------------------------------------------------------------------ #
    # Profile history (legacy table)
    # ------------------------------------------------------------------ #
    def insert_profile_changes(
        self, steamid: str, changes: dict[str, tuple[Any, Any]], at: float
    ) -> None:
        for field_name, (old, new) in changes.items():
            self._write(
                """INSERT INTO profile_history (steamid, field_name, old_value, new_value, occurred_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    steamid,
                    field_name,
                    None if old is None else str(old),
                    None if new is None else str(new),
                    to_iso(at),
                ),
            )

    def profile_changes(
        self, steamid: str | None = None, field_name: str | None = None, limit: int = 1000
    ) -> list[dict[str, Any]]:
        sql = "SELECT steamid, field_name, old_value, new_value, occurred_at FROM profile_history WHERE 1=1"
        params: list[Any] = []
        if steamid:
            sql += " AND steamid = ?"
            params.append(steamid)
        if field_name:
            sql += " AND field_name = ?"
            params.append(field_name)
        sql += " ORDER BY occurred_at DESC LIMIT ?"
        params.append(limit)
        return [
            {
                "steamid": r["steamid"],
                "field": r["field_name"],
                "old": r["old_value"],
                "new": r["new_value"],
                "at": from_iso(r["occurred_at"]) or 0.0,
            }
            for r in self._query(sql, params)
        ]

    # ------------------------------------------------------------------ #
    # Generic events
    # ------------------------------------------------------------------ #
    def add_event(
        self, steamid: str, kind: str, summary: str, at: float, data: dict[str, Any] | None = None
    ) -> None:
        self._write(
            "INSERT INTO events (steamid, kind, occurred_at, summary, data) VALUES (?, ?, ?, ?, ?)",
            (steamid, kind, at, summary, json.dumps(data, ensure_ascii=False) if data else None),
        )

    def events(
        self, steamid: str | None = None, kinds: Iterable[str] | None = None, limit: int = 1000
    ) -> list[dict[str, Any]]:
        sql = "SELECT steamid, kind, occurred_at, summary, data FROM events WHERE 1=1"
        params: list[Any] = []
        if steamid:
            # tracker-wide gaps (steamid '') belong to every profile's history
            sql += " AND (steamid = ? OR (steamid = '' AND kind = 'gap'))"
            params.append(steamid)
        kinds = list(kinds or [])
        if kinds:
            sql += f" AND kind IN ({','.join('?' for _ in kinds)})"
            params.extend(kinds)
        sql += " ORDER BY occurred_at DESC LIMIT ?"
        params.append(limit)
        out = []
        for r in self._query(sql, params):
            out.append(
                {
                    "steamid": r["steamid"],
                    "kind": r["kind"],
                    "at": float(r["occurred_at"]),
                    "summary": r["summary"],
                    "data": json.loads(r["data"]) if r["data"] else {},
                }
            )
        return out

    # ------------------------------------------------------------------ #
    # Snapshots
    # ------------------------------------------------------------------ #
    def get_snapshot(self, steamid: str, kind: str) -> tuple[Any, float] | None:
        rows = self._query(
            "SELECT data, taken_at FROM snapshots WHERE steamid = ? AND kind = ?", (steamid, kind)
        )
        if not rows:
            return None
        try:
            return json.loads(rows[0]["data"]), float(rows[0]["taken_at"])
        except json.JSONDecodeError:
            return None

    def put_snapshot(self, steamid: str, kind: str, data: Any, at: float) -> None:
        self._write(
            """INSERT INTO snapshots (steamid, kind, taken_at, data) VALUES (?, ?, ?, ?)
               ON CONFLICT(steamid, kind) DO UPDATE SET taken_at = excluded.taken_at, data = excluded.data""",
            (steamid, kind, at, json.dumps(data, ensure_ascii=False, separators=(",", ":"))),
        )

    # ------------------------------------------------------------------ #
    # Playtime log & activity points
    # ------------------------------------------------------------------ #
    def log_playtime(self, steamid: str, samples: Iterable[tuple[int, int]], at: float) -> None:
        rows = [(steamid, int(appid), at, int(minutes)) for appid, minutes in samples]
        if not rows:
            return
        with self._lock:
            conn = self.conn
            own = not conn.in_transaction
            if own:
                conn.execute("BEGIN")
            try:
                conn.executemany(
                    "INSERT OR REPLACE INTO playtime_log (steamid, appid, taken_at, minutes) VALUES (?, ?, ?, ?)",
                    rows,
                )
                if own:
                    conn.execute("COMMIT")
            except BaseException:
                if own:
                    conn.execute("ROLLBACK")
                raise

    def playtime_log(self, steamid: str, since: float | None = None) -> list[dict[str, Any]]:
        sql = "SELECT appid, taken_at, minutes FROM playtime_log WHERE steamid = ?"
        params: list[Any] = [steamid]
        if since is not None:
            sql += " AND taken_at >= ?"
            params.append(since)
        sql += " ORDER BY appid, taken_at"
        return [
            {"appid": r["appid"], "at": float(r["taken_at"]), "minutes": r["minutes"]}
            for r in self._query(sql, params)
        ]

    def add_activity_points(self, steamid: str, source: str, points: Iterable[tuple[str, float]]) -> int:
        added = 0
        with self._lock:
            conn = self.conn
            own = not conn.in_transaction
            if own:
                conn.execute("BEGIN")
            try:
                for ref, at in points:
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO activity_points (steamid, source, ref, at) VALUES (?, ?, ?, ?)",
                        (steamid, source, str(ref), float(at)),
                    )
                    added += cursor.rowcount
                if own:
                    conn.execute("COMMIT")
            except BaseException:
                if own:
                    conn.execute("ROLLBACK")
                raise
        return added

    def activity_points(self, steamid: str, source: str | None = None) -> list[tuple[str, float]]:
        sql = "SELECT source, at FROM activity_points WHERE steamid = ?"
        params: list[Any] = [steamid]
        if source:
            sql += " AND source = ?"
            params.append(source)
        sql += " ORDER BY at"
        return [(r["source"], float(r["at"])) for r in self._query(sql, params)]

    def activity_point_refs(self, steamid: str, source: str, since: float | None = None) -> list[tuple[str, float]]:
        sql = "SELECT ref, at FROM activity_points WHERE steamid = ? AND source = ?"
        params: list[Any] = [steamid, source]
        if since is not None:
            sql += " AND at >= ?"
            params.append(since)
        return [(r["ref"], float(r["at"])) for r in self._query(sql + " ORDER BY at", params)]

    def activity_refs(self, steamid: str, source: str, prefix: str) -> set[str]:
        rows = self._query(
            "SELECT ref FROM activity_points WHERE steamid = ? AND source = ? AND ref LIKE ?",
            (steamid, source, prefix + "%"),
        )
        return {r["ref"] for r in rows}

    # ------------------------------------------------------------------ #
    # Tracker runs (when the tracker itself was watching)
    # ------------------------------------------------------------------ #
    def start_run(self, at: float) -> int:
        return self._write("INSERT INTO tracker_runs (started_at, last_beat) VALUES (?, ?)", (at, at))

    def beat_run(self, run_id: int, at: float) -> None:
        self._write("UPDATE tracker_runs SET last_beat = MAX(last_beat, ?) WHERE id = ?", (at, run_id))

    def end_run(self, run_id: int, at: float) -> None:
        self._write("UPDATE tracker_runs SET ended_at = MAX(started_at, ?) WHERE id = ?", (at, run_id))

    def last_activity_before(self, run_id: int) -> float | None:
        """When the tracker last worked before this run: its previous runs, or (for databases
        older than run tracking) the newest presence observation."""
        rows = self._query(
            "SELECT MAX(COALESCE(ended_at, last_beat)) AS t FROM tracker_runs WHERE id != ?", (run_id,)
        )
        if rows and rows[0]["t"] is not None:
            return float(rows[0]["t"])
        rows = self._query("SELECT MAX(ended_at) AS t FROM presence")
        return float(rows[0]["t"]) if rows and rows[0]["t"] is not None else None

    def first_run_at(self) -> float | None:
        rows = self._query("SELECT MIN(started_at) AS t FROM tracker_runs")
        return float(rows[0]["t"]) if rows and rows[0]["t"] is not None else None

    def runs(self, since: float | None = None) -> list[tuple[float, float]]:
        sql = "SELECT started_at, COALESCE(ended_at, last_beat) AS ended FROM tracker_runs"
        params: list[Any] = []
        if since is not None:
            sql += " WHERE COALESCE(ended_at, last_beat) >= ?"
            params.append(since)
        sql += " ORDER BY started_at"
        return [(float(r["started_at"]), float(r["ended"])) for r in self._query(sql, params)]

    # ------------------------------------------------------------------ #
    # Library checks (time base for playtime deltas)
    # ------------------------------------------------------------------ #
    def log_library_check(self, steamid: str, at: float) -> None:
        self._write("INSERT OR IGNORE INTO library_checks (steamid, at) VALUES (?, ?)", (steamid, at))

    def library_checks(self, steamid: str, since: float | None = None) -> list[float]:
        sql = "SELECT at FROM library_checks WHERE steamid = ?"
        params: list[Any] = [steamid]
        if since is not None:
            sql += " AND at >= ?"
            params.append(since)
        return [float(r["at"]) for r in self._query(sql + " ORDER BY at", params)]

    # ------------------------------------------------------------------ #
    # Lobby / game-server sightings (playing together)
    # ------------------------------------------------------------------ #
    def record_lobby(
        self,
        steamid: str,
        lobby_id: str | None,
        server_id: str | None,
        game_id: str | None,
        game_name: str | None,
        at: float,
        gap: float,
    ) -> int:
        """Extend the current sighting when the profile is still in the same lobby/server."""
        rows = self._query(
            "SELECT id, lobby_id, server_id, last_seen FROM lobby_sightings WHERE steamid = ? "
            "ORDER BY last_seen DESC LIMIT 1",
            (steamid,),
        )
        if rows:
            r = rows[0]
            same = (r["lobby_id"] or None) == lobby_id and (r["server_id"] or None) == server_id
            if same and at - float(r["last_seen"]) <= gap:
                self._write("UPDATE lobby_sightings SET last_seen = ? WHERE id = ?", (at, r["id"]))
                return int(r["id"])
        return self._write(
            "INSERT INTO lobby_sightings (steamid, lobby_id, server_id, game_id, game_name, first_seen, last_seen) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (steamid, lobby_id, server_id, game_id, game_name, at, at),
        )

    def lobby_sightings(self, steamids: Iterable[str] | None = None, since: float | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM lobby_sightings WHERE 1=1"
        params: list[Any] = []
        ids = list(steamids or [])
        if ids:
            sql += f" AND steamid IN ({','.join('?' for _ in ids)})"
            params.extend(ids)
        if since is not None:
            sql += " AND last_seen >= ?"
            params.append(since)
        return [
            {
                "steamid": r["steamid"],
                "lobby": r["lobby_id"],
                "server": r["server_id"],
                "game_id": r["game_id"],
                "game": r["game_name"],
                "start": float(r["first_seen"]),
                "end": float(r["last_seen"]),
            }
            for r in self._query(sql + " ORDER BY first_seen", params)
        ]

    PROFILE_TABLES = (
        "profiles", "presence", "status_events", "game_sessions", "profile_history", "events",
        "snapshots", "playtime_log", "activity_points", "library_checks", "lobby_sightings",
    )

    def purge(self, steamid: str) -> None:
        """Delete everything stored about one profile."""
        with self.transaction() as conn:
            for table in self.PROFILE_TABLES:
                conn.execute(f"DELETE FROM {table} WHERE steamid = ?", (steamid,))

    # ------------------------------------------------------------------ #
    # Diagnostics
    # ------------------------------------------------------------------ #
    def log_fetch_error(self, targets: int, error: str, at: float) -> None:
        self._write(
            "INSERT INTO fetch_log (occurred_at, targets, received, error) VALUES (?, ?, 0, ?)",
            (to_iso(at), targets, error[:500]),
        )

    def counts(self) -> dict[str, int]:
        out = {}
        for table in (
            "profiles",
            "presence",
            "game_sessions",
            "status_events",
            "profile_history",
            "events",
            "snapshots",
            "playtime_log",
            "activity_points",
            "tracker_runs",
            "library_checks",
            "lobby_sightings",
        ):
            out[table] = self._query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
        return out

    def size_bytes(self) -> int:
        total = 0
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.path) + suffix)
            if path.exists():
                total += path.stat().st_size
        return total


def _split_sql(script: str) -> list[str]:
    return [s.strip() for s in script.split(";") if s.strip()]


def _presence(row: sqlite3.Row) -> PresenceRow:
    return PresenceRow(
        id=row["id"],
        steamid=row["steamid"],
        state=int(row["state"]),
        game_id=row["game_id"],
        game_name=row["game_name"],
        client=row["client"],
        started_at=float(row["started_at"]),
        ended_at=float(row["ended_at"]),
        is_open=bool(row["is_open"]),
    )


def _session(row: sqlite3.Row) -> SessionRow:
    keys = row.keys()
    return SessionRow(
        id=row["id"],
        steamid=row["steamid"],
        game_name=row["game_name"],
        game_id=row["game_id"],
        started_at=from_iso(row["started_at"]) or 0.0,
        ended_at=from_iso(row["ended_at"]),
        duration=row["duration_seconds"],
        start_observed=bool(row["start_observed"]) if "start_observed" in keys else True,
    )

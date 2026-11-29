import json
import sqlite3

import pytest

from steam_tracker.database import SCHEMA_VERSION, Database, DatabaseError

LEGACY_SCHEMA = """
CREATE TABLE profiles (steamid TEXT PRIMARY KEY, snapshot_json TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE profile_history (id INTEGER PRIMARY KEY AUTOINCREMENT, steamid TEXT NOT NULL, field_name TEXT NOT NULL,
    old_value TEXT, new_value TEXT, occurred_at TEXT NOT NULL);
CREATE TABLE status_events (id INTEGER PRIMARY KEY AUTOINCREMENT, steamid TEXT NOT NULL, old_state INTEGER NOT NULL,
    new_state INTEGER NOT NULL, occurred_at TEXT NOT NULL);
CREATE TABLE game_sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, steamid TEXT NOT NULL, game_name TEXT NOT NULL,
    game_id TEXT, started_at TEXT NOT NULL, ended_at TEXT, duration_seconds INTEGER);
CREATE TABLE fetch_log (id INTEGER PRIMARY KEY AUTOINCREMENT, occurred_at TEXT NOT NULL, targets INTEGER NOT NULL,
    received INTEGER NOT NULL, error TEXT);
"""


def make_legacy(path):
    conn = sqlite3.connect(path)
    conn.executescript(LEGACY_SCHEMA)
    snapshot = {"steamid": "1", "personaname": "Old", "personastate": 1, "avatarfull": "", "gameextrainfo": None}
    conn.execute("INSERT INTO profiles VALUES ('1', ?, '2026-05-08T18:35:49+00:00')", (json.dumps(snapshot),))
    conn.execute("INSERT INTO status_events (steamid, old_state, new_state, occurred_at) "
                 "VALUES ('1', 1, 3, '2026-05-08T18:43:23.1+00:00')")
    conn.execute("INSERT INTO game_sessions (steamid, game_name, game_id, started_at, ended_at, duration_seconds) "
                 "VALUES ('1', 'Dota 2', '570', '2026-05-08T18:00:00+00:00', '2026-05-08T19:00:00+00:00', 3600)")
    conn.execute("INSERT INTO game_sessions (steamid, game_name, game_id, started_at) "
                 "VALUES ('1', 'Rust', '252490', '2026-05-08T19:10:00+00:00')")
    conn.commit()
    conn.close()


def test_legacy_database_is_migrated_in_place(tmp_path):
    path = tmp_path / "legacy.db"
    make_legacy(path)
    db = Database(path).connect()
    assert db.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    data, updated = db.get_profile("1")
    assert data["personaname"] == "Old" and updated > 0
    sessions = db.sessions("1")
    assert {s.game_name for s in sessions} == {"Dota 2", "Rust"}
    assert all(s.start_observed for s in sessions)  # legacy sessions default to observed
    assert db.open_session_row("1").game_name == "Rust"
    assert db.last_status_event("1")[:2] == (1, 3)
    assert db.counts()["presence"] == 0
    db.close()
    # second open is a no-op
    Database(path).connect().close()


def test_newer_schema_is_refused(tmp_path):
    path = tmp_path / "future.db"
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.close()
    with pytest.raises(DatabaseError):
        Database(path).connect()


def test_presence_and_snapshots_roundtrip(tmp_path):
    db = Database(tmp_path / "x.db").connect()
    pid = db.open_presence("1", 1, "730", "Counter-Strike 2", "desktop", 100.0)
    db.touch_presence(pid, 160.0)
    db.close_presence(pid, 190.0)
    row = db.presence("1")[0]
    assert (row.started_at, row.ended_at, row.is_open, row.duration) == (100.0, 190.0, False, 90.0)
    assert row.key == (1, "730", "desktop")
    db.put_snapshot("1", "bans", {"vac": False}, 5.0)
    db.put_snapshot("1", "bans", {"vac": True}, 6.0)
    assert db.get_snapshot("1", "bans") == ({"vac": True}, 6.0)
    assert db.add_activity_points("1", "achievement", [("730:A", 1.0), ("730:A", 1.0), ("730:B", 2.0)]) == 2
    assert db.activity_refs("1", "achievement", "730:") == {"730:A", "730:B"}
    with db.transaction():
        db.add_event("1", "level", "Level 1 → 2", 7.0, {"old": 1})
    assert db.events("1")[0]["data"] == {"old": 1}
    db.close()


def test_transaction_rolls_back(tmp_path):
    db = Database(tmp_path / "x.db").connect()
    with pytest.raises(RuntimeError), db.transaction():
        db.add_event("1", "level", "x", 1.0)
        raise RuntimeError("boom")
    assert db.events("1") == []
    db.close()

"""Run the web GUI against fictional demo data and an in-memory Steam (no API key, no network).

    python -m tests.web_demo                  # opens the browser
    python -m tests.web_demo --port 8800 --no-browser --dir /tmp/st-demo

Used for development, screenshots and the end-to-end API tests.
"""
from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path
from typing import Any

from steam_tracker.database import Database, to_iso

from .demo_data import DEMO_PLAYERS, GAMES, LOBBY, build_demo
from .fakes import FakeSteam, summary

# Live state for each demo player when the demo starts: (personastate, appid or None, minutes in that state, flags)
LIVE = {
    "Kestrel": (1, 730, 74, 0),
    "mira.exe": (1, None, 23, 0),
    "Brickwall": (3, None, 41, 0),
    "QuietFox": (0, None, 0, 0),
    "nocturne": (1, 730, 52, 0),
}
# Kestrel and nocturne are in the same Counter-Strike 2 lobby right now.
LIVE_LOBBY = {"Kestrel", "nocturne"}

# An untracked profile, for the Lookup page: only Steam knows about it.
LOOKUP_ID = "76561198100000009"
LOOKUP_NAME = "Sable"


def _raw_library(snapshot: dict[str, Any]) -> dict[str, Any]:
    games = []
    for appid, e in snapshot["games"].items():
        games.append({
            "appid": int(appid), "name": e[0], "playtime_forever": e[1], "playtime_2weeks": e[2],
            "rtime_last_played": e[3], "playtime_windows_forever": e[4], "playtime_mac_forever": e[5],
            "playtime_linux_forever": e[6], "playtime_deck_forever": e[7], "has_community_visible_stats": bool(e[8]),
        })
    return {"game_count": snapshot["count"], "games": games}


def _raw_bans(sid: str, b: dict[str, Any]) -> dict[str, Any]:
    return {"SteamId": sid, "VACBanned": b["vac"], "NumberOfVACBans": b["vac_count"], "NumberOfGameBans": b["game_bans"],
            "CommunityBanned": b["community"], "EconomyBan": b["economy"], "DaysSinceLastBan": b["days_since_last"]}


def make_live(db: Database, steam: FakeSteam, now: float, *, write: bool = True) -> None:
    """Give each demo player a current state that started a while ago, as if the tracker had been running.

    With write=False only the fake Steam is updated (for a database that already holds the live rows)."""
    for p in DEMO_PLAYERS:
        state, appid, minutes, flags = LIVE[p.name]
        since = now - minutes * 60
        game = GAMES.get(appid) if appid else None
        profile = db.get_profile(p.steamid)
        raw = dict(profile[0]) if profile else {}
        live = summary(p.steamid, name=p.name, state=state, game=game, gameid=str(appid) if appid else None,
                       flags=flags, country=p.country, timecreated=raw.get("timecreated", 1_400_000_000),
                       lastlogoff=int(now - (minutes + 600) * 60) if state else int(now - 5 * 3600))
        if not p.country:
            live.pop("loccountrycode", None)
        if p.name in LIVE_LOBBY and appid:
            live["lobbysteamid"] = LOBBY
        steam.set(live)
        if not write:
            continue
        if state == 0:
            db.upsert_profile(p.steamid, live, now - 20)
            continue
        iso = to_iso(since)  # the older tables store ISO-8601 text, the newer ones epoch seconds
        with db.transaction() as conn:
            conn.execute("DELETE FROM presence WHERE steamid = ? AND started_at >= ?", (p.steamid, since))
            conn.execute("UPDATE presence SET ended_at = ? WHERE steamid = ? AND ended_at > ?", (since, p.steamid, since))
            conn.execute("DELETE FROM status_events WHERE steamid = ? AND occurred_at >= ?", (p.steamid, iso))
            conn.execute("DELETE FROM game_sessions WHERE steamid = ? AND started_at >= ?", (p.steamid, iso))
            conn.execute(
                "UPDATE game_sessions SET ended_at = ?, duration_seconds = CAST(? - strftime('%s', started_at) AS INTEGER) "
                "WHERE steamid = ? AND ended_at > ?",
                (iso, since, p.steamid, iso),
            )
            conn.execute(
                "INSERT INTO presence (steamid, state, game_id, game_name, client, started_at, ended_at, is_open) "
                "VALUES (?, ?, ?, ?, 'desktop', ?, ?, 1)",
                (p.steamid, state, str(appid) if appid else None, game, since, now - 20),
            )
        db.insert_status_event(p.steamid, 0, state, since)
        if appid:
            db.open_session(p.steamid, game, str(appid), since, True)
        db.upsert_profile(p.steamid, live, now - 20)


def make_fake_steam(db: Database, now: float) -> FakeSteam:
    steam = FakeSteam()
    for p in DEMO_PLAYERS:
        sid = p.steamid
        steam.vanity[p.name.lower().replace(".", "")] = sid
        lib = db.get_snapshot(sid, "library")
        if lib:
            steam.library[sid] = _raw_library(lib[0])
        bans = db.get_snapshot(sid, "bans")
        if bans:
            steam.bans[sid] = _raw_bans(sid, bans[0])
        level = db.get_snapshot(sid, "level")
        if level:
            lv = level[0]
            steam.badges_data[sid] = {"player_level": lv["level"], "player_xp": lv["xp"],
                                      "player_xp_needed_to_level_up": lv["xp_to_next"], "badges": [{}] * lv["badges"]}
        friends = db.get_snapshot(sid, "friends")
        if friends:
            steam.friends[sid] = [{"steamid": f, "friend_since": t} for f, t in friends[0]["friends"].items()]
        unlocks: dict[int, list[dict[str, Any]]] = {}
        for ref, at in db._query("SELECT ref, at FROM activity_points WHERE steamid = ? AND source = 'achievement'", (sid,)):
            appid = int(str(ref).split(":")[0])
            unlocks.setdefault(appid, []).append({"apiname": ref, "achieved": 1, "unlocktime": int(at), "name": f"Feat {len(unlocks.get(appid, [])) + 1}"})
        for appid in p.games:
            locked = [{"apiname": f"{appid}:L{i}", "achieved": 0, "unlocktime": 0} for i in range(12)]
            steam.achievements[(sid, appid)] = unlocks.get(appid, []) + locked
    _add_lookup_profile(steam, now)
    return steam


def _add_lookup_profile(steam: FakeSteam, now: float) -> None:
    """A Japanese player who is only visible through Steam (achievement + last-played history)."""
    import random

    rng = random.Random(9)
    sid = LOOKUP_ID
    steam.set(summary(sid, name=LOOKUP_NAME, state=0, country="JP", timecreated=int(now - 9.4 * 365 * 86400),
                      lastlogoff=int(now - 7 * 3600)))
    steam.vanity["sable"] = sid
    local = 9  # UTC+9: evenings 19:00-01:00 local -> 10:00-16:00 UTC
    def evening(days_back: float) -> int:
        day = int((now - days_back * 86400) // 86400) * 86400
        hour = rng.choice([19, 20, 21, 21, 22, 22, 23, 0]) - local
        return int(day + (hour % 24) * 3600 + rng.randint(0, 3599))
    games = [(1245620, "ELDEN RING", 412), (1086940, "Baldur's Gate 3", 233), (413150, "Stardew Valley", 98),
             (1091500, "Cyberpunk 2077", 141), (892970, "Valheim", 57)]
    steam.library[sid] = {"game_count": 64, "games": [
        {"appid": a, "name": n, "playtime_forever": h * 60, "playtime_2weeks": 600 if i == 0 else 0,
         "rtime_last_played": evening(i * 9 + 1), "playtime_windows_forever": h * 60, "has_community_visible_stats": True}
        for i, (a, n, h) in enumerate(games)
    ] + [{"appid": 910000 + i, "name": f"Indie Game {i}", "playtime_forever": rng.choice([0, 45, 300]),
          "rtime_last_played": evening(rng.uniform(20, 600))} for i in range(59)]}
    for a, _n, _h in games:
        steam.achievements[(sid, a)] = [
            {"apiname": f"{a}:{i}", "achieved": 1, "unlocktime": evening(rng.uniform(1, 400)), "name": f"Feat {i}"} for i in range(rng.randint(8, 22))
        ] + [{"apiname": f"{a}:L{i}", "achieved": 0, "unlocktime": 0} for i in range(10)]
    steam.bans[sid] = {"SteamId": sid, "VACBanned": False, "NumberOfVACBans": 0, "NumberOfGameBans": 0,
                       "CommunityBanned": False, "EconomyBan": "none", "DaysSinceLastBan": 0}
    steam.badges_data[sid] = {"player_level": 38, "player_xp": 9000, "player_xp_needed_to_level_up": 150, "badges": [{}] * 22}
    steam.friends[sid] = [{"steamid": str(76561198300000000 + i), "friend_since": int(now - i * 40 * 86400)} for i in range(41)]


def prepare(directory: Path, now: float | None = None) -> tuple[Path, FakeSteam]:
    """Create config.json + database in `directory`; return the config path and the fake Steam."""
    now = time.time() if now is None else now
    directory.mkdir(parents=True, exist_ok=True)
    db_path = directory / "steam_tracker.db"
    for old in directory.glob("steam_tracker.db*"):
        old.unlink()
    config, db = build_demo(db_path, now, days=24)
    steam = make_fake_steam(db, now)
    make_live(db, steam, now)
    db.close()
    config.poll_interval = 30
    config.language = "auto"
    config.save(directory / "config.json")
    return directory / "config.json", steam


def create(directory: Path, now: float | None = None):
    from steam_tracker.web.app import WebApp

    config_path, steam = prepare(directory, now)
    return WebApp(config_path, client_factory=lambda key, **_kw: steam), steam


def main() -> None:
    from steam_tracker.web.server import create_server, serve, server_url

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--dir", type=Path, default=None)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    directory = args.dir or Path(tempfile.mkdtemp(prefix="steam-tracker-demo-"))
    app, _steam = create(directory)
    server = create_server(app, "127.0.0.1", args.port)
    print(f"Demo data in {directory}")
    print(f"Steam Tracker demo running at {server_url(server)}  (Ctrl+C to stop)")
    try:
        serve(app, server, open_browser=not args.no_browser)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

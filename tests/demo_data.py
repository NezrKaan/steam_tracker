"""Build a realistic demo database (fictional players) for screenshots and UI tests."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

from steam_tracker.collectors import normalize_library
from steam_tracker.config import TrackerConfig
from steam_tracker.database import Database

from .synthetic import DAY, EPOCH, HOUR, Person, presence_rows

GAMES = {
    730: "Counter-Strike 2",
    570: "Dota 2",
    1172470: "Apex Legends",
    252490: "Rust",
    1245620: "ELDEN RING",
    1086940: "Baldur's Gate 3",
    892970: "Valheim",
    413150: "Stardew Valley",
    105600: "Terraria",
    1091500: "Cyberpunk 2077",
    271590: "Grand Theft Auto V",
    578080: "PUBG: BATTLEGROUNDS",
}


@dataclass
class DemoPlayer:
    steamid: str
    name: str
    country: str | None
    person: Person
    games: list[int]
    library_size: int = 120
    level: int = 25
    friends: int = 80
    vac: int = 0
    old_name: str | None = None
    mobile_share: float = 0.0
    extra: dict = field(default_factory=dict)


DEMO_PLAYERS = [
    DemoPlayer("76561198100000001", "Kestrel", "TR", Person(3, sleep_start=1.0), [730, 1172470, 252490],
               library_size=214, level=47, friends=132, old_name="kestrel_cs", mobile_share=0.1),
    DemoPlayer("76561198100000002", "mira.exe", "DE", Person(1, sleep_start=0.0), [1086940, 892970, 413150],
               library_size=86, level=21, friends=58),
    DemoPlayer("76561198100000003", "Brickwall", None, Person(-5, sleep_start=1.5, works=False), [570, 105600],
               library_size=301, level=63, friends=211, vac=1),
    DemoPlayer("76561198100000004", "QuietFox", "BR", Person(-3, sleep_start=0.5), [1245620, 1091500, 271590],
               library_size=47, level=12, friends=34, mobile_share=0.25),
    DemoPlayer("76561198100000005", "nocturne", "TR", Person(3, sleep_start=4.5, works=False), [578080, 730],
               library_size=65, level=30, friends=77),
]


def build_demo(path: Path, now: float, days: int = 21, seed: int = 4) -> tuple[TrackerConfig, Database]:
    db = Database(path).connect()
    for idx, player in enumerate(DEMO_PLAYERS):
        _populate(db, player, now, days, random.Random(seed + idx))
    config = TrackerConfig(api_key="0" * 32, target_users=[p.steamid for p in DEMO_PLAYERS], database_path=str(path))
    config._path = path.parent / "config.json"
    return config, db


def _populate(db: Database, player: DemoPlayer, now: float, days: int, rng: random.Random) -> None:
    sid = player.steamid
    start = now - days * DAY
    # Synthetic rows start on a Monday (EPOCH); shift by whole weeks so weekdays stay right.
    weeks_back = int((now - EPOCH) // (7 * DAY)) - (days // 7 + 2)
    shift = weeks_back * 7 * DAY
    total_days = int((now - (EPOCH + shift)) // DAY) + 2
    rows = presence_rows(player.person, total_days, seed=rng.randrange(10_000), steamid=sid)
    offset = shift

    prev = None
    session = None
    game_seconds: dict[int, float] = {}
    achievements: list[tuple[str, float]] = []
    last_played: dict[int, float] = {}
    for r in rows:
        s, e = r.started_at + offset, min(r.ended_at + offset, now)
        if e <= s or s < start:
            continue
        game = None
        if r.game_name:
            game = player.games[int(s // (5 * HOUR)) % len(player.games)]
        client = None
        if r.state:
            client = "mobile" if (not game and rng.random() < player.mobile_share) else "desktop"
        db.conn.execute(
            "INSERT INTO presence (steamid, state, game_id, game_name, client, started_at, ended_at, is_open) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (sid, r.state, str(game) if game else None, GAMES.get(game) if game else None, client, s, e),
        )
        if prev is not None and prev[0] != r.state:
            db.insert_status_event(sid, prev[0], r.state, s)
        if session and (game != session[0]):
            dur = int(session[2] - session[1])
            if dur >= 120:
                sess_id = db.open_session(sid, GAMES[session[0]], str(session[0]), session[1], True)
                db.close_session(sess_id, session[2])
            session = None
        if game:
            session = (game, session[1] if session else s, e)
            game_seconds[game] = game_seconds.get(game, 0) + (e - s)
            last_played[game] = e
            if rng.random() < 0.15:
                achievements.append((f"{game}:A{len(achievements)}", rng.uniform(s, e)))
        prev = (r.state, e)
    if session:
        sess_id = db.open_session(sid, GAMES[session[0]], str(session[0]), session[1], True)
        db.close_session(sess_id, session[2])

    online_times = [row[0] for row in db.conn.execute(
        "SELECT started_at FROM presence WHERE steamid = ? AND state = 1", (sid,)).fetchall()]

    # live-ish profile snapshot
    db.upsert_profile(
        sid,
        {
            "steamid": sid,
            "personaname": player.name,
            "personastate": 0,
            "communityvisibilitystate": 3,
            "profileurl": f"https://steamcommunity.com/profiles/{sid}/",
            "avatarfull": "https://avatars.steamstatic.com/" + "a" * 40 + "_full.jpg",
            "timecreated": int(now - (3 + len(player.name)) * 365 * DAY),
            **({"loccountrycode": player.country} if player.country else {}),
        },
        now - 3600,
    )

    # library
    games = []
    for appid, name in GAMES.items():
        hours = game_seconds.get(appid, 0) / 60 + (rng.randint(600, 6000) if appid in player.games else rng.randint(60, 1500))
        games.append({
            "appid": appid, "name": name, "playtime_forever": int(hours),
            "playtime_2weeks": int(game_seconds.get(appid, 0) / 60 * 0.6),
            "rtime_last_played": int(last_played.get(appid, (rng.choice(online_times) if online_times else now) - rng.randint(4, 120) * 7 * DAY)),
            "playtime_windows_forever": int(hours * 0.95), "playtime_deck_forever": int(hours * 0.05),
            "has_community_visible_stats": True,
        })
    for i in range(player.library_size - len(games)):
        played = rng.choice([0, 0, 0, 30, 90, 400])
        when = 0
        if played and online_times:
            when = int(rng.choice(online_times) - rng.randint(4, 120) * 7 * DAY)  # same hour of day/week, months ago
        games.append({"appid": 900000 + i, "name": f"Indie Game {i}", "playtime_forever": played,
                      "rtime_last_played": when, "has_community_visible_stats": False})
    library = normalize_library({"game_count": len(games), "games": games})
    db.put_snapshot(sid, "library", library, now - 900)
    db.add_activity_points(sid, "last_played", [(f"{a}:{int(e[3])}", float(e[3])) for a, e in library["games"].items() if e[3]])
    db.add_activity_points(sid, "achievement", achievements)
    db.put_snapshot(sid, "achievements", {str(g): {"checked": now, "unlocked": 20, "total": 40} for g in player.games}, now - 900)
    db.put_snapshot(sid, "level", {"level": player.level, "xp": player.level * 230, "xp_to_next": 120, "badges": player.level // 2}, now - 900)
    db.put_snapshot(sid, "bans", {"vac": bool(player.vac), "vac_count": player.vac, "game_bans": 0, "community": False,
                                  "economy": "none", "days_since_last": 412 if player.vac else 0}, now - 900)
    db.put_snapshot(sid, "friends", {"private": False, "friends": {str(76561198200000000 + i): int(now - i * 9 * DAY) for i in range(player.friends)}}, now - 900)
    db.add_event(sid, "level", f"Level {player.level - 1} → {player.level}", now - 2.2 * DAY)
    db.add_event(sid, "friends", "Added friend Lumen", now - 1.4 * DAY, {"change": "added"})
    db.add_event(sid, "playtime", f"+2h 10m in {GAMES[player.games[0]]}", now - 0.8 * DAY)
    if player.old_name:
        db.insert_profile_changes(sid, {"personaname": (player.old_name, player.name)}, now - 6 * DAY)

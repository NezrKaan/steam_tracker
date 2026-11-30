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


# Aggregate friend-country counts per demo player (what the tracker stores: totals only).
FRIEND_COUNTRIES = {
    "Kestrel": {"TR": 84, "DE": 9, "NL": 4, "US": 3, "AZ": 3},
    "mira.exe": {"DE": 31, "AT": 6, "PL": 4, "TR": 2},
    "Brickwall": {"US": 118, "CA": 14, "GB": 6, "MX": 3},
    "QuietFox": {"BR": 22, "PT": 3, "AR": 2},
    "nocturne": {"TR": 51, "AZ": 4, "DE": 2},
}
BRICKWALL_REGIONS = {"US-NY": 41, "US-FL": 17, "US-PA": 12, "US-TX": 9, "US-CA": 6}
LOBBY = "109775241500000042"  # shared lobby of Kestrel and nocturne in the demo


def build_demo(path: Path, now: float, days: int = 21, seed: int = 4) -> tuple[TrackerConfig, Database]:
    db = Database(path).connect()
    for idx, player in enumerate(DEMO_PLAYERS):
        _populate(db, player, now, days, random.Random(seed + idx))
    _story(db, now, days, random.Random(seed + 99))
    config = TrackerConfig(api_key="0" * 32, target_users=[p.steamid for p in DEMO_PLAYERS], database_path=str(path))
    config._path = path.parent / "config.json"
    return config, db


def _set_presence(db: Database, sid: str, a: float, b: float, state: int, game: int | None) -> None:
    """Make [a, b] one presence row (the rows around it are trimmed)."""
    conn = db.conn
    rows = conn.execute(
        "SELECT id, state, game_id, game_name, client, started_at, ended_at FROM presence "
        "WHERE steamid = ? AND ended_at > ? AND started_at < ?", (sid, a, b)).fetchall()
    for r in rows:
        rid, st, gid, gname, client, s0, e0 = r
        conn.execute("DELETE FROM presence WHERE id = ?", (rid,))
        if s0 < a:
            conn.execute("INSERT INTO presence (steamid, state, game_id, game_name, client, started_at, ended_at, is_open) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, 0)", (sid, st, gid, gname, client, s0, a))
        if e0 > b:
            conn.execute("INSERT INTO presence (steamid, state, game_id, game_name, client, started_at, ended_at, is_open) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, 0)", (sid, st, gid, gname, client, b, e0))
    if state >= 0:
        conn.execute("INSERT INTO presence (steamid, state, game_id, game_name, client, started_at, ended_at, is_open) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                     (sid, state, str(game) if game else None, GAMES.get(game) if game else None,
                      "desktop" if state else None, a, b))


def _story(db: Database, now: float, days: int, rng: random.Random) -> None:
    """Tracker downtime, play while appearing offline, two friends playing together, and
    the friends' country counts, on top of the synthetic presence."""
    by_name = {p.name: p for p in DEMO_PLAYERS}
    day0 = (now // DAY) * DAY  # today 00:00 UTC
    first = now - days * DAY

    # -- tracker downtime: never offline, just unknown ---------------------------------
    gaps = [
        (day0 - 9 * DAY + 2 * HOUR, day0 - 8 * DAY + 9 * HOUR, "stopped"),
        (day0 - 3 * DAY + 9 * HOUR, day0 - 3 * DAY + 13 * HOUR, "stopped"),
        (day0 - 5 * DAY + 14 * HOUR, day0 - 5 * DAY + 14 * HOUR + 40 * 60, "unreachable"),
    ]
    for a, b, _reason in gaps:
        for p in DEMO_PLAYERS:
            _set_presence(db, p.steamid, a, b, -1, None)
    stopped = sorted((a, b) for a, b, r in gaps if r == "stopped")
    t = first
    for a, b in stopped:
        db.conn.execute("INSERT INTO tracker_runs (started_at, last_beat, ended_at) VALUES (?, ?, ?)", (t, a, a))
        t = b
    db.conn.execute("INSERT INTO tracker_runs (started_at, last_beat, ended_at) VALUES (?, ?, ?)", (t, now - 20, now - 20))
    texts = {"stopped": "Tracker was not running for {d} · counted as unknown",
             "unreachable": "Steam was unreachable for {d} · counted as unknown"}
    for a, b, reason in gaps:
        hours, rem = divmod(int(b - a), 3600)
        d = f"{hours}h {rem // 60:02d}m" if hours else f"{rem // 60}m"
        db.add_event("", "gap", texts[reason].format(d=d), b, {"start": a, "end": b, "reason": reason})

    # -- two friends in the same lobby -------------------------------------------------
    kes, noc = by_name["Kestrel"], by_name["nocturne"]
    for back, lobby in ((2, True), (5, True), (7, False), (11, True)):
        a = day0 - back * DAY + 18 * HOUR + rng.randint(0, 20) * 60
        b = a + rng.randint(85, 130) * 60
        for p in (kes, noc):
            _set_presence(db, p.steamid, a, b, 1, 730)
        if lobby:
            for p in (kes, noc):
                db.conn.execute(
                    "INSERT INTO lobby_sightings (steamid, lobby_id, server_id, game_id, game_name, first_seen, last_seen) "
                    "VALUES (?, ?, NULL, '730', 'Counter-Strike 2', ?, ?)", (p.steamid, LOBBY, a + 60, b - 30))
            db.add_event(kes.steamid, "together", "Playing Counter-Strike 2 together with nocturne (same lobby)", a + 60,
                         {"with": noc.steamid, "with_name": noc.name, "game": "Counter-Strike 2", "basis": "lobby"})
            db.add_event(noc.steamid, "together", "Playing Counter-Strike 2 together with Kestrel (same lobby)", a + 60,
                         {"with": kes.steamid, "with_name": kes.name, "game": "Counter-Strike 2", "basis": "lobby"})
    for me, other in ((kes, noc), (noc, kes)):
        snap = db.get_snapshot(me.steamid, "friends")
        friends = dict(snap[0]["friends"]) if snap else {}
        friends[other.steamid] = int(now - 400 * DAY)
        db.put_snapshot(me.steamid, "friends", {"private": False, "friends": friends}, now - 900)

    # -- Kestrel plays Rust late at night while appearing offline ---------------------
    hidden: list[tuple[float, float, int]] = []
    # 23:15 in Türkiye (20:15 UTC): the two older nights, and the latest such night before now
    latest = day0 + 20 * HOUR + 15 * 60
    if latest + 2.6 * HOUR > now:
        latest -= DAY
    starts = [day0 - back * DAY + 20 * HOUR + 15 * 60 for back in (6, 4)] + [latest]
    for a in starts:
        b = a + rng.randint(110, 150) * 60
        _set_presence(db, kes.steamid, a - 20 * 60, b + 25 * 60, 0, None)
        hidden.append((a, b, 252490))
    a, b, appid = hidden[1]
    db.add_activity_points(kes.steamid, "achievement", [(f"{appid}:NIGHT_RAID", a + 0.6 * (b - a))])
    db.add_activity_points(kes.steamid, "last_played", [(f"{appid}:{int(b)}", float(int(b)))])
    db.add_event(kes.steamid, "hidden", "Played Rust while appearing offline · about 2h 20m", b + 30 * 60,
                 {"game": "Rust", "appid": appid, "start": a, "end": b, "evidence": ["playtime"]})

    # -- library reads every 30 minutes while the tracker ran -------------------------
    down = [(a, b) for a, b, _ in gaps]
    for p in DEMO_PLAYERS:
        _library_log(db, p.steamid, first, now, down, hidden if p is kes else [])

    # -- friends' countries (counts only) ----------------------------------------------
    for p in DEMO_PLAYERS:
        countries = FRIEND_COUNTRIES[p.name]
        data = {"checked": sum(countries.values()) + 17, "with_country": sum(countries.values()),
                "countries": countries, "regions": BRICKWALL_REGIONS if p.name == "Brickwall" else {},
                "friends": p.friends}
        db.put_snapshot(p.steamid, "friend_countries", data, now - 3 * HOUR)


def _library_log(db: Database, sid: str, start: float, now: float, down: list, hidden: list) -> None:
    """Library checks and playtime samples as the tracker would have recorded them: Steam
    counts visible and hidden play alike."""
    rows = db.conn.execute(
        "SELECT game_id, started_at, ended_at FROM presence WHERE steamid = ? AND state != 0 AND game_id IS NOT NULL",
        (sid,)).fetchall()
    played: dict[int, list[tuple[float, float]]] = {}
    for gid, a, b in rows:
        played.setdefault(int(gid), []).append((a, b))
    for a, b, appid in hidden:
        played.setdefault(appid, []).append((a, b))
    lib = db.get_snapshot(sid, "library")
    base = {int(k): int(v[1]) for k, v in (lib[0]["games"] if lib else {}).items()}

    def minutes(appid: int, t: float) -> int:
        secs = sum(max(0.0, min(b, t) - a) for a, b in played.get(appid, []))
        return max(0, base.get(appid, 0) - int(sum(b - a for a, b in played.get(appid, [])) // 60)) + int(secs // 60)

    last: dict[int, int] = {}
    t = start + 600
    while t < now:
        if not any(a <= t <= b for a, b in down):
            db.log_library_check(sid, t)
            changed = []
            for appid in played:
                m = minutes(appid, t)
                if last.get(appid) != m:
                    changed.append((appid, m))
                    last[appid] = m
            if changed:
                db.log_playtime(sid, changed, t)
        t += 1800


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
    evening = lambda i: int((now // DAY - i * 9) * DAY + ((rng.uniform(17, 24.5) - player.person.utc_offset) % 24) * HOUR)  # noqa: E731
    db.put_snapshot(sid, "friends", {"private": False, "friends": {str(76561198200000000 + i): evening(i) for i in range(player.friends)}}, now - 900)
    db.add_event(sid, "level", f"Level {player.level - 1} → {player.level}", now - 2.2 * DAY)
    db.add_event(sid, "friends", "Added friend Lumen", now - 1.4 * DAY, {"change": "added"})
    db.add_event(sid, "playtime", f"+2h 10m in {GAMES[player.games[0]]}", now - 0.8 * DAY)
    if player.old_name:
        db.insert_profile_changes(sid, {"personaname": (player.old_name, player.name)}, now - 6 * DAY)

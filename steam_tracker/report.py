"""Assemble everything known about one profile: live API data + stored history.

`build_report` never writes to the database, so it is safe to run while the
tracker is running in another terminal.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import fmt
from .analysis.activity import (
    ActivitySummary,
    HourGrid,
    LibrarySummary,
    SessionSummary,
    hour_grid,
    summarize_library,
    summarize_presence,
    summarize_sessions,
)
from .analysis.hidden import HiddenPlay
from .analysis.timezone import TimezoneEstimate, estimate_timezone
from .analysis.together import Partner
from .collectors import (
    FRIEND_COUNTRY_LIMIT,
    achievement_candidates,
    count_friend_countries,
    fetch_achievements,
    last_played_points,
    normalize_bans,
    normalize_friends,
    normalize_level,
    normalize_library,
)
from .config import TrackerConfig
from .database import Database, PresenceRow
from .evidence import Gap, friend_times, gather, tracked_partners
from .models import Player
from .steam_api import InvalidAPIKey, SteamAPIError, SteamClient, TargetNotFound
from .steamid import parse_target
from .timeline import TimelineItem, build_timeline

logger = logging.getLogger(__name__)

Progress = Callable[[str, int, int], None]


@dataclass
class ReportData:
    steamid: str
    now: float
    tracked: bool = False
    live: bool = False
    player: Player | None = None
    errors: list[str] = field(default_factory=list)
    bans: dict[str, Any] | None = None
    level: dict[str, Any] | None = None
    friends: dict[str, Any] | None = None
    friend_changes: list[dict[str, Any]] = field(default_factory=list)
    library: dict[str, Any] | None = None
    library_summary: LibrarySummary | None = None
    achievements: dict[str, int] = field(default_factory=dict)
    presence: list[PresenceRow] = field(default_factory=list)  # with hidden play written in
    observed: list[PresenceRow] = field(default_factory=list)  # as tracked
    hidden: list[HiddenPlay] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    partners: list[Partner] = field(default_factory=list)
    friend_countries: dict[str, Any] | None = None
    since: float = 0.0
    activity: ActivitySummary | None = None
    sessions: SessionSummary | None = None
    grid: HourGrid | None = None
    grid_offset: float = 0.0
    grid_clock: str = ""
    timezone: TimezoneEstimate | None = None
    point_counts: dict[str, int] = field(default_factory=dict)
    point_hours: list[float] = field(default_factory=list)
    timeline: list[TimelineItem] = field(default_factory=list)
    name_history: list[tuple[float, str, str]] = field(default_factory=list)
    last_seen: float | None = None
    session_rows: list[Any] = field(default_factory=list)
    playtime_samples: list[dict[str, Any]] = field(default_factory=list)


def resolve_steamid(text: str, client: SteamClient | None, db: Database | None = None) -> str:
    """Resolve without the API when possible (SteamID formats, stored names)."""
    try:
        ref = parse_target(text)
    except ValueError as exc:
        raise TargetNotFound(str(exc)) from exc
    if ref.steamid:
        return ref.steamid
    if db is not None:
        lowered = text.strip().lower()
        for sid, (data, _updated) in db.all_profiles().items():
            if str(data.get("personaname", "")).lower() == lowered:
                return sid
    if client is None:
        raise TargetNotFound(f"Cannot resolve {text!r} without a Steam API key")
    return client.resolve_target(text)


def build_report(
    steamid: str,
    *,
    config: TrackerConfig | None,
    db: Database | None,
    client: SteamClient | None,
    deep_games: int = 20,
    days: int = 120,
    progress: Progress | None = None,
    now: float | None = None,
) -> ReportData:
    now = time.time() if now is None else now
    report = ReportData(steamid=steamid, now=now, since=now - days * 86400)
    report.tracked = bool(config and steamid in config.target_users)
    step = progress or (lambda label, done, total: None)

    stored = db.get_profile(steamid) if db else None
    if stored:
        report.player = Player.from_api(stored[0])
        report.last_seen = stored[1]

    # ---------------------------------------------------------------- live
    live_points: dict[str, list[float]] = {"achievements": [], "last_played": []}
    if client is not None:
        step("Profile", 0, 1)
        try:
            summaries = client.player_summaries([steamid])
        except InvalidAPIKey:
            raise
        except SteamAPIError as exc:
            report.errors.append(f"Live data unavailable: {exc}")
            summaries = None
        if summaries is not None:
            if steamid not in summaries:
                raise TargetNotFound(f"Steam has no profile {steamid}")
            report.player = Player.from_api(summaries[steamid])
            report.live = True
            report.last_seen = now
            report.bans = normalize_bans(_safe(report, "bans", lambda: client.player_bans([steamid]).get(steamid)))
            step("Level & badges", 0, 1)
            report.level = normalize_level(_safe(report, "level", lambda: client.badges(steamid)))
            step("Friends", 0, 1)
            friends = _safe(report, "friends", lambda: client.friend_list(steamid), default=...)
            if friends is not ...:
                report.friends = normalize_friends(friends)
                live_points["friends"] = friend_times(report.friends)
                if report.friends["friends"] and (config is None or config.collect.friend_countries):
                    step("Friends' countries", 0, 1)
                    ordered = sorted(report.friends["friends"].items(), key=lambda kv: kv[1] or 0, reverse=True)
                    ids = [sid for sid, _ in ordered[:FRIEND_COUNTRY_LIMIT]]
                    found = _safe(report, "friends", lambda: client.player_summaries(ids))
                    if found is not None:
                        report.friend_countries = count_friend_countries(found)
                        report.friend_countries["friends"] = len(report.friends["friends"])
            step("Library", 0, 1)
            library = _safe(report, "library", lambda: client.owned_games(steamid), default=...)
            if library is not ...:
                report.library = normalize_library(library)
                live_points["last_played"] = [t for _ref, t in last_played_points(report.library)]
            if deep_games and report.library and not report.library.get("private"):
                candidates = achievement_candidates(report.library, deep_games)
                games = report.library["games"]
                scanned = unlocked = perfect = 0
                for i, appid in enumerate(candidates):
                    step(f"Achievements · {games[str(appid)][0]}", i, len(candidates))
                    result = _safe(report, "achievements", lambda a=appid: fetch_achievements(client, steamid, a))
                    if result is None:
                        continue
                    items, total = result
                    scanned += 1
                    unlocked += len(items)
                    perfect += int(total > 0 and len(items) == total)
                    live_points["achievements"].extend(ts for _api, ts, _name in items)
                report.achievements = {"games": scanned, "unlocked": unlocked, "perfect": perfect}

    # ---------------------------------------------------------------- stored
    if db is not None:
        if report.bans is None:
            report.bans = _snapshot(db, steamid, "bans")
        if report.level is None:
            report.level = _snapshot(db, steamid, "level")
        if report.friends is None:
            report.friends = _snapshot(db, steamid, "friends")
        if report.library is None:
            report.library = _snapshot(db, steamid, "library")
        if not report.achievements:
            state = _snapshot(db, steamid, "achievements") or {}
            if state:
                report.achievements = {
                    "games": sum(1 for v in state.values() if v.get("total")),
                    "unlocked": sum(int(v.get("unlocked", 0)) for v in state.values()),
                    "perfect": sum(1 for v in state.values() if v.get("total") and v.get("unlocked") == v.get("total")),
                }
        report.friend_changes = db.events(steamid, kinds=["friends"], limit=20)
        report.timeline = build_timeline(db, steamid, limit=14)
        report.name_history = [
            (c["at"], c["old"] or "", c["new"] or "") for c in db.profile_changes(steamid, field_name="personaname", limit=10)
        ]

    # ---------------------------------------------------------------- evidence
    p = report.player
    country, region = (p.country, p.region) if p else (None, None)
    if db is not None:
        evidence = gather(
            db,
            steamid,
            since=report.since,
            until=now,
            country=country,
            region=region,
            points={k: v for k, v in live_points.items() if v},
        )
        report.observed, report.presence = evidence.observed, evidence.rows
        report.hidden, report.gaps = evidence.hidden, evidence.gaps
        if report.friend_countries is None:
            report.friend_countries = evidence.friend_countries
        points = evidence.points
        targets = list(config.target_users) if config else []
        if steamid in targets and len(targets) > 1:
            report.partners = tracked_partners(db, steamid, targets, since=report.since)
    else:
        points = {k: sorted(set(v)) for k, v in live_points.items() if v}

    report.library_summary = summarize_library(report.library)
    report.point_counts = {k: len(v) for k, v in points.items()}

    # ---------------------------------------------------------------- analysis
    report.timezone = estimate_timezone(
        report.presence,
        points,
        country=country,
        region=region,
        friend_countries=report.friend_countries,
        iterations=200,
    )

    tz = report.timezone
    if tz.usable and tz.local_offset is not None:
        report.grid_offset = tz.local_offset
        report.grid_clock = f"their local time ({tz.label}, estimated)"
    else:
        report.grid_offset = fmt.display_offset_hours(now)
        report.grid_clock = f"your time ({_offset_label(report.grid_offset)})"

    if report.presence:
        report.activity = summarize_presence(report.presence, offset_hours=report.grid_offset)
        report.grid = hour_grid(report.presence, offset_hours=report.grid_offset)
    if db is not None:
        sessions = db.sessions(steamid, since=now - days * 86400)
        report.session_rows = sessions
        if sessions:
            report.sessions = summarize_sessions(sessions, now=now, last_seen=report.last_seen)
        report.playtime_samples = db.playtime_log(steamid, since=now - 31 * 86400)

    timed = {k: v for k, v in points.items() if k in ("achievements", "last_played")}
    if timed:
        shift = report.grid_offset * 3600
        hours = [0.0] * 24
        for ts_list in timed.values():
            for ts in ts_list:
                hours[int(((ts + shift) // 3600) % 24)] += 1
        report.point_hours = hours
    return report


def _safe(report: ReportData, what: str, fn: Callable[[], Any], default: Any = None) -> Any:
    try:
        return fn()
    except InvalidAPIKey:
        raise
    except SteamAPIError as exc:
        msg = f"{what}: {exc}"
        if msg not in report.errors:
            report.errors.append(msg)
        return default


def _snapshot(db: Database, steamid: str, kind: str) -> Any:
    snap = db.get_snapshot(steamid, kind)
    return snap[0] if snap else None


def _offset_label(offset: float) -> str:
    from .analysis.geo import format_offset

    return format_offset(offset)

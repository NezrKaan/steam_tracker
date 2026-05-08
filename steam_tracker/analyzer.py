"""Statistical analysis & reports over the tracked history."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from .database import Database
from .models import PersonaState


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def _format_duration(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, _ = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return f"{seconds}s"


async def per_user_summary(db: Database, steamid: str | None = None) -> list[dict[str, Any]]:
    """Aggregate playtime + status counts per user."""
    sessions = await db.fetch_sessions(steamid=steamid, only_closed=True, limit=10_000)
    status_events = await db.fetch_status_events(steamid=steamid, limit=10_000)

    by_user_play: dict[str, int] = defaultdict(int)
    by_user_session_count: dict[str, int] = defaultdict(int)
    by_user_top_game: dict[str, Counter] = defaultdict(Counter)

    for s in sessions:
        sid = s["steamid"]
        dur = s["duration_seconds"] or 0
        by_user_play[sid] += dur
        by_user_session_count[sid] += 1
        by_user_top_game[sid][s["game_name"]] += dur

    by_user_status_count: dict[str, int] = defaultdict(int)
    for ev in status_events:
        by_user_status_count[ev["steamid"]] += 1

    all_sids = set(by_user_play) | set(by_user_status_count)
    if steamid:
        all_sids.add(steamid)

    out = []
    for sid in all_sids:
        profile = await db.get_profile(sid)
        top_games = by_user_top_game[sid].most_common(3)
        out.append(
            {
                "steamid": sid,
                "personaname": profile.personaname if profile else "Unknown",
                "total_playtime_seconds": by_user_play[sid],
                "total_playtime_human": _format_duration(by_user_play[sid]),
                "session_count": by_user_session_count[sid],
                "status_changes": by_user_status_count[sid],
                "top_games": [
                    {"name": name, "seconds": secs, "human": _format_duration(secs)}
                    for name, secs in top_games
                ],
            }
        )
    out.sort(key=lambda r: r["total_playtime_seconds"], reverse=True)
    return out


async def hourly_activity_heatmap(db: Database, steamid: str) -> list[list[int]]:
    """Return a 7x24 grid (weekday x hour) of session-start counts."""
    sessions = await db.fetch_sessions(steamid=steamid, only_closed=False, limit=10_000)
    grid = [[0] * 24 for _ in range(7)]
    for s in sessions:
        dt = _parse(s["started_at"])
        grid[dt.weekday()][dt.hour] += 1
    return grid


async def session_length_stats(db: Database, steamid: str | None = None) -> dict[str, Any]:
    sessions = await db.fetch_sessions(steamid=steamid, only_closed=True, limit=10_000)
    durations = [s["duration_seconds"] for s in sessions if s["duration_seconds"]]
    if not durations:
        return {"count": 0}
    durations.sort()
    n = len(durations)
    median = durations[n // 2]
    return {
        "count": n,
        "min_seconds": durations[0],
        "max_seconds": durations[-1],
        "mean_seconds": sum(durations) // n,
        "median_seconds": median,
        "min_human": _format_duration(durations[0]),
        "max_human": _format_duration(durations[-1]),
        "mean_human": _format_duration(sum(durations) // n),
        "median_human": _format_duration(median),
    }


async def status_distribution(db: Database, steamid: str | None = None) -> dict[str, int]:
    """How often does the target end up in each persona state?"""
    events = await db.fetch_status_events(steamid=steamid, limit=10_000)
    counter: Counter = Counter()
    for ev in events:
        counter[PersonaState(ev["new_state"]).label] += 1
    return dict(counter)


async def recent_timeline(
    db: Database, steamid: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    """Merged chronological timeline of all events (status, session, profile)."""
    status = await db.fetch_status_events(steamid=steamid, limit=limit)
    sessions = await db.fetch_sessions(steamid=steamid, only_closed=False, limit=limit)
    profile = await db.fetch_profile_changes(steamid=steamid, limit=limit)

    events: list[tuple[datetime, dict[str, Any]]] = []

    for ev in status:
        events.append(
            (
                _parse(ev["occurred_at"]),
                {
                    "type": "status",
                    "steamid": ev["steamid"],
                    "occurred_at": ev["occurred_at"],
                    "summary": (
                        f"{PersonaState(ev['old_state']).label} -> "
                        f"{PersonaState(ev['new_state']).label}"
                    ),
                },
            )
        )

    for s in sessions:
        events.append(
            (
                _parse(s["started_at"]),
                {
                    "type": "session_start",
                    "steamid": s["steamid"],
                    "occurred_at": s["started_at"],
                    "summary": f"Started {s['game_name']}",
                },
            )
        )
        if s["ended_at"]:
            events.append(
                (
                    _parse(s["ended_at"]),
                    {
                        "type": "session_end",
                        "steamid": s["steamid"],
                        "occurred_at": s["ended_at"],
                        "summary": (
                            f"Stopped {s['game_name']} "
                            f"({_format_duration(s['duration_seconds'] or 0)})"
                        ),
                    },
                )
            )

    for ch in profile:
        events.append(
            (
                _parse(ch["occurred_at"]),
                {
                    "type": "profile_change",
                    "steamid": ch["steamid"],
                    "occurred_at": ch["occurred_at"],
                    "summary": (
                        f"{ch['field_name']}: {ch['old_value']!r} -> {ch['new_value']!r}"
                    ),
                },
            )
        )

    events.sort(key=lambda x: x[0], reverse=True)
    return [payload for _, payload in events[:limit]]

"""Merged, chronological history from every table."""
from __future__ import annotations

from dataclasses import dataclass

from . import fmt
from .database import Database
from .engine import describe_change
from .models import PersonaState

TIMELINE_KINDS = (
    "status",
    "play",
    "stop",
    "profile",
    "bans",
    "level",
    "friends",
    "library",
    "playtime",
    "achievements",
    "together",
    "hidden",
    "gap",
)
# events about games rather than daily activity; shown only with game details on (show_games)
GAME_KINDS = frozenset({"level", "library", "playtime", "achievements"})


@dataclass(frozen=True)
class TimelineItem:
    at: float
    kind: str
    steamid: str
    text: str
    data: dict | None = None


def build_timeline(
    db: Database,
    steamid: str | None = None,
    *,
    limit: int = 50,
    kinds: set[str] | None = None,
    since: float | None = None,
) -> list[TimelineItem]:
    kinds = set(kinds or TIMELINE_KINDS)
    fetch = max(limit * 3, 200)
    items: list[TimelineItem] = []

    if "status" in kinds:
        for ev in db.status_events(steamid, limit=fetch):
            old = PersonaState.parse(ev["old_state"]).label
            new = PersonaState.parse(ev["new_state"]).label
            items.append(TimelineItem(ev["at"], "status", ev["steamid"], f"{old} → {new}"))

    if kinds & {"play", "stop"}:
        for s in db.sessions(steamid, limit=fetch):
            if "play" in kinds:
                text = s.game_name if s.start_observed else f"{s.game_name} (already playing)"
                items.append(TimelineItem(s.started_at, "play", s.steamid, text))
            if "stop" in kinds and s.ended_at is not None:
                items.append(
                    TimelineItem(s.ended_at, "stop", s.steamid, f"{s.game_name} · {fmt.duration(s.duration)}")
                )

    if "profile" in kinds:
        for ch in db.profile_changes(steamid, limit=fetch):
            items.append(TimelineItem(ch["at"], "profile", ch["steamid"], describe_change(ch["field"], ch["old"], ch["new"])))

    other = kinds - {"status", "play", "stop", "profile"}
    if other:
        for ev in db.events(steamid, kinds=other, limit=fetch):
            items.append(TimelineItem(ev["at"], ev["kind"], ev["steamid"], ev["summary"], ev["data"] or None))

    if since is not None:
        items = [i for i in items if i.at >= since]
    if steamid is None:
        items = _one_per_pair(items)
    items.sort(key=lambda i: i.at, reverse=True)
    return items[:limit]


def _one_per_pair(items: list[TimelineItem]) -> list[TimelineItem]:
    """A "playing together" event is stored for both profiles; across profiles show it once."""
    seen: set[tuple[float, frozenset[str]]] = set()
    out = []
    for item in items:
        if item.kind == "together" and item.data and item.data.get("with"):
            key = (round(item.at), frozenset((item.steamid, str(item.data["with"]))))
            if key in seen:
                continue
            seen.add(key)
        out.append(item)
    return out

"""JSON shapes consumed by the web GUI."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from .. import fmt
from ..analysis import geo
from ..analysis.activity import (
    DAY,
    daily_series,
    daily_windows,
    day_label,
    first_online,
    online_seconds,
    playtime_daily,
    session_histogram,
    split_by_day,
    typical_day,
    weekday_of,
)
from ..analysis.hidden import HIDDEN_CLIENT, HiddenPlay, apply_hidden
from ..analysis.timezone import TEMPLATE, TimezoneEstimate
from ..collectors import bans_clean
from ..database import Database, PresenceRow
from ..engine import FIRST_LOOKBACK, TargetView, TrackerEvent
from ..evidence import Gap
from ..insights import build_insights, hourly_windows
from ..models import CLIENT_LABELS, VISIBILITY_LABELS, PersonaState, Player
from ..report import ReportData
from ..steamid import to_steam2, to_steam3
from ..timeline import TimelineItem

DAILY_DAYS = 60
RHYTHM_DAYS = 30
STRIP_DAYS = 14


def _r(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


def state_key(state: PersonaState | None, in_game: bool, public: bool = True) -> str:
    if not public:
        return "private"
    if state is None:
        return "unknown"
    if in_game and state.is_online:
        return "ingame"
    return {
        PersonaState.OFFLINE: "offline",
        PersonaState.ONLINE: "online",
        PersonaState.BUSY: "busy",
        PersonaState.AWAY: "away",
        PersonaState.SNOOZE: "snooze",
        PersonaState.LOOKING_TO_TRADE: "online",
        PersonaState.LOOKING_TO_PLAY: "online",
    }[state]


def tz_brief(tz: TimezoneEstimate | None) -> dict[str, Any] | None:
    if tz is None or tz.local_offset is None:
        return None
    return {"label": tz.label, "offset": tz.local_offset, "confidence": tz.confidence, "usable": tz.usable}


def tz_hourly(tz: TimezoneEstimate | None) -> list[float | None] | None:
    """Typical activity per UTC hour (0..1), used for the day ribbons."""
    if tz is None or not tz.profile or not any(tz.profile):
        return None
    return [_r(v, 3) for v in tz.profile]


def player_brief(p: Player | None) -> dict[str, Any]:
    if p is None:
        return {}
    return {
        "name": p.name,
        "avatar": p.avatar_url,
        "profile_url": p.profile_url,
        "country": p.country,
        "public": p.is_public,
    }


def view_to_json(v: TargetView, avatar: str | None = None) -> dict[str, Any]:
    return {
        "steamid": v.steamid,
        "name": v.name,
        "avatar": avatar,
        "found": v.found,
        "seen": v.seen,
        "public": v.public,
        "state": state_key(v.state, bool(v.game), v.public) if v.seen and v.found else ("missing" if not v.found else "waiting"),
        "game": v.game,
        "client": v.client,
        "client_label": CLIENT_LABELS.get(v.client or "", None),
        "since": v.since,
        "since_exact": v.since_exact,
        "today_online": round(v.today_online),
        "last_online": v.last_online,
        "last_seen": v.last_seen,
        "country": v.country,
        "tz": tz_brief(v.tz),
        "hourly": tz_hourly(v.tz),
        "level": v.level,
        "banned": v.banned,
        "hidden_today": round(v.hidden_today),
        "hidden_last": v.hidden_last,
        "together": v.together,
        "first_today": v.first_today,
        "first_today_exact": v.first_today_exact,
    }


def event_to_json(seq: int, e: TrackerEvent | TimelineItem, name: str | None = None, history: bool = False) -> dict[str, Any]:
    return {
        "seq": seq,
        "kind": e.kind,
        "steamid": e.steamid,
        "name": name if name is not None else getattr(e, "name", ""),
        "text": e.text,
        "at": e.at,
        "level": getattr(e, "level", "info"),
        "history": history,
        "data": _event_data(e),
    }


def _event_data(e: TrackerEvent | TimelineItem) -> dict[str, Any] | None:
    """The few event fields the GUI needs to translate and link an event."""
    data = getattr(e, "data", None) or {}
    keep = {k: data[k] for k in ("reason", "start", "end", "with", "with_name", "game", "basis", "minutes") if k in data}
    return keep or None


def db_views(
    db: Database,
    steamids: list[str],
    now: float | None = None,
    tz_for: Callable[..., TimezoneEstimate | None] | None = None,
    hidden_for: Callable[[str], tuple[float, dict[str, Any] | None, list[HiddenPlay]]] | None = None,
) -> list[dict[str, Any]]:
    """Last known state from the database (used while the tracker is not running)."""
    now = time.time() if now is None else now
    start = fmt.day_start(now)

    out = []
    for sid in steamids:
        stored = db.get_profile(sid)
        if not stored:
            out.append({"steamid": sid, "name": sid, "seen": False, "found": True, "state": "waiting", "public": True})
            continue
        p, updated = Player.from_api(stored[0]), stored[1]
        stale = now - updated > 900
        level = db.get_snapshot(sid, "level")
        bans = db.get_snapshot(sid, "bans")
        tz = tz_for(sid, p.country, p.region) if tz_for else None
        hidden_today, hidden_last, hidden = hidden_for(sid) if hidden_for else (0.0, None, [])
        rows = db.presence(sid, since=start - FIRST_LOOKBACK)
        first = first_online(apply_hidden(rows, hidden) if hidden else rows, start, now)
        out.append(
            {
                "steamid": sid,
                "name": p.name,
                "avatar": p.avatar_url,
                "found": True,
                "seen": True,
                "public": p.is_public,
                "state": state_key(p.state, p.in_game, p.is_public),
                "stale": stale,
                "game": p.game_name if p.is_public and p.in_game else None,
                "client": p.client,
                "client_label": CLIENT_LABELS.get(p.client or "", None),
                "since": None,
                "since_exact": False,
                "today_online": round(online_seconds(rows, start, now) + hidden_today),
                "first_today": first[0] if first else None,
                "first_today_exact": bool(first and first[1]),
                "hidden_today": round(hidden_today),
                "hidden_last": hidden_last,
                "together": [],
                "last_online": db.last_online_at(sid),
                "last_seen": updated,
                "country": p.country,
                "tz": tz_brief(tz),
                "hourly": tz_hourly(tz),
                "level": level[0].get("level") if level else None,
                "banned": bool(bans) and not bans_clean(bans[0]),
            }
        )
    return out


# --------------------------------------------------------------------------- #
# Full profile report
# --------------------------------------------------------------------------- #
def report_to_json(r: ReportData, lang: str = "en") -> dict[str, Any]:
    p = r.player
    tz = r.timezone
    offset = r.grid_offset
    data: dict[str, Any] = {
        "steamid": r.steamid,
        "steam2": to_steam2(r.steamid),
        "steam3": to_steam3(r.steamid),
        "tracked": r.tracked,
        "live": r.live,
        "generated_at": r.now,
        "last_seen": r.last_seen,
        "errors": r.errors,
        "clock": {"offset": offset, "label": geo.format_offset(offset), "theirs": bool(tz and tz.usable)},
    }
    if p is not None:
        data["player"] = {
            **player_brief(p),
            "state": state_key(p.state, p.in_game, p.is_public),
            "game": p.game_name if p.is_public and p.in_game else None,
            "client": p.client,
            "visibility": VISIBILITY_LABELS.get(p.visibility, str(p.visibility)),
            "country_name": geo.country_name(p.country, lang),
            "region_name": geo.region_name(p.country, p.region),
            "realname": p.realname,
            "created": p.created,
            "last_logoff": p.last_logoff,
        }
    else:
        data["player"] = {"name": r.steamid}

    lib = r.library_summary
    data["profile"] = {
        "level": r.level,
        "bans": r.bans,
        "bans_clean": bans_clean(r.bans) if r.bans else None,
        "friends": None
        if r.friends is None
        else {
            "private": bool(r.friends.get("private")),
            "count": len(r.friends.get("friends", {})),
            "newest": max(r.friends.get("friends", {}).values(), default=None),
            "added": sum(1 for e in r.friend_changes if e["data"].get("change") == "added"),
            "removed": sum(1 for e in r.friend_changes if e["data"].get("change") == "removed"),
        },
        "library": None
        if lib is None
        else {
            "count": lib.count,
            "played": lib.played,
            "hours": round(lib.minutes / 60, 1),
            "hours_2weeks": round(lib.minutes_2weeks / 60, 1),
            "platforms": {k: round(v / 60, 1) for k, v in lib.platforms.items()},
            "last_played": {"name": lib.last_played.name, "at": lib.last_played.last_played} if lib.last_played else None,
        },
        "library_private": bool(r.library and r.library.get("private")),
        "achievements": r.achievements or None,
    }

    a = r.activity
    s = r.sessions
    usual = typical_day(daily_windows(r.presence, offset)) if r.presence else None
    data["kpis"] = {
        # when they usually come online and log off, hours on the chart clock (may pass 24)
        "usual": None
        if usual is None
        else {"first": _r(usual.first), "last": _r(usual.last), "spread": _r(usual.spread), "days": usual.days},
        "observed_days": _r(a.days, 1) if a else 0,
        "coverage": _r(a.coverage, 3) if a else None,
        "online_per_day": round(a.per_day(a.online)) if a else None,
        "in_game_per_day": round(a.per_day(a.in_game)) if a else None,
        "online_total": round(a.online) if a else 0,
        "in_game_total": round(a.in_game) if a else 0,
        "active_days": a.active_days if a else 0,
        "observed_full_days": a.observed_days if a else 0,
        "longest_online": round(a.longest_online) if a else None,
        "sessions": s.count if s else 0,
        "median_session": round(s.median) if s and s.complete else None,
        "longest_session": {"seconds": round(s.longest), "game": s.longest_game, "at": s.longest_start} if s and s.longest else None,
        "first_seen": a.first_seen if a else None,
        "last_online": max((row.ended_at for row in r.presence if row.state != 0), default=None),
        "hidden_total": round(sum(h.seconds for h in r.hidden)),
        "hidden_per_day": round(a.per_day(sum(h.seconds for h in r.hidden))) if a else None,
        "untracked_total": round(sum(g.seconds for g in r.gaps)),
    }
    data["coverage"] = {
        "hidden": [h.to_dict() for h in r.hidden[-300:]],
        "gaps": [g.to_dict() for g in r.gaps[-300:]],
    }

    charts: dict[str, Any] = {}
    shift = offset * 3600
    hidden_spans = [(h.start, h.end) for h in r.hidden]
    gap_spans = [(g.start, g.end) for g in r.gaps]
    if r.presence:
        days = daily_series(r.presence, offset)[-DAILY_DAYS:]
        hidden_by_day = {d: sum(b - a for a, b in v) for d, v in split_by_day(hidden_spans, shift).items()}
        gaps_by_day = {d: sum(b - a for a, b in v) for d, v in split_by_day(gap_spans, shift).items()}
        charts["daily"] = [
            {
                "date": d.date,
                "weekday": d.weekday,
                "online": _r(d.online / 3600),
                "in_game": _r(d.in_game / 3600),
                "hidden": _r(hidden_by_day.get(d.day, 0.0)),  # hours, part of in_game
                "observed": _r(d.observed / 3600),
                "untracked": _r(gaps_by_day.get(d.day, 0.0)),
            }
            for d in days
        ]
        windows = daily_windows(r.presence, offset)[-RHYTHM_DAYS:]
        rhythm_shift = shift - 5 * 3600
        rhythm_gaps = split_by_day(gap_spans, rhythm_shift)
        watching = r.last_seen is not None and r.now - r.last_seen < 600

        def live(w: Any) -> bool:
            """Still online: the last stretch ends at the latest check of a running tracker."""
            end = w.day * DAY + w.last * 3600 - rhythm_shift
            return bool(watching and w.last_open and abs(end - (r.last_seen or 0)) < 600)

        charts["rhythm"] = [
            {
                "date": w.date,
                "first": _r(w.first + 5),
                "last": _r(w.last + 5),
                "online": _r(w.online / 3600),
                "first_open": w.first_open,
                "last_open": w.last_open and not live(w),
                "live": live(w),
                "gaps": [[_r(a + 5), _r(b + 5)] for a, b in rhythm_gaps.get(w.day, [])],
            }
            for w in windows
        ]
        strips = day_strips(r.presence, r.gaps, offset, r.now)
        if strips:
            charts["strips"] = strips
    if r.grid is not None:
        charts["hourly"] = [_r(v, 4) for v in r.grid.hourly("online")]
        windows = hourly_windows(r)
        if windows:
            # [start, length] in the chart's own clock, from the chart's own data (not the
            # timezone estimate, whose quiet hours can come from achievements or friendships)
            charts["hourly_quiet"] = list(windows[1])
        charts["heatmap"] = [[_r(v, 4) for v in row] for row in r.grid.matrix("online")]
    if a is not None:
        charts["games"] = [{"name": n, "hours": _r(sec / 3600)} for n, sec in a.games[:10]]
        charts["clients"] = {k: _r(v / 3600) for k, v in a.clients.items() if k != HIDDEN_CLIENT}
        states = dict(a.states)
        hidden_total = sum(h.seconds for h in r.hidden)
        if hidden_total:
            states[1] = max(0.0, states.get(1, 0.0) - hidden_total)  # hidden rows are stored as online
        charts["states"] = {
            PersonaState.parse(k).name.lower(): _r(v / 3600) for k, v in sorted(states.items()) if v > 0
        }
        if hidden_total:
            charts["states"]["hidden"] = _r(hidden_total / 3600)
    if lib is not None:
        charts["library_top"] = [{"name": g.name, "hours": _r(g.minutes / 60)} for g in lib.top[:10] if g.minutes]
        charts["library_recent"] = [{"name": g.name, "hours": _r(g.minutes_2weeks / 60)} for g in lib.recent[:10]]
    if r.session_rows:
        labels = ["<15m", "15–30m", "30m–1h", "1–2h", "2–4h", "4h+"] if lang != "tr" else ["<15 dk", "15–30 dk", "30 dk–1 sa", "1–2 sa", "2–4 sa", "4 sa+"]
        counts = session_histogram(r.session_rows)
        if sum(counts):
            charts["sessions"] = [{"label": labels[i], "count": c} for i, c in enumerate(counts)]
    if r.playtime_samples:
        per_day = playtime_daily(r.playtime_samples, offset)
        if per_day:
            last = max(per_day)
            charts["playtime"] = [
                {"date": day_label(d), "hours": _r(per_day.get(d, 0.0) / 60)} for d in range(last - 29, last + 1)
            ]
    if r.point_hours and sum(r.point_hours) >= 10:
        charts["points_hourly"] = [round(v) for v in r.point_hours]
    fc = friend_countries_json(r.friend_countries, lang)
    if fc:
        charts["friend_countries"] = fc
    if r.partners:
        charts["together"] = [partner.to_dict() for partner in r.partners]
    data["charts"] = charts

    if tz is not None:
        data["timezone"] = timezone_to_json(tz, lang)
    data["insights"] = [i.to_dict() for i in build_insights(r, lang)]
    data["timeline"] = [{"at": i.at, "kind": i.kind, "text": i.text, "data": _event_data(i)} for i in r.timeline]
    data["name_history"] = [{"at": at, "old": old, "new": new} for at, old, new in r.name_history]
    return data


def timezone_to_json(tz: TimezoneEstimate, lang: str = "en") -> dict[str, Any]:
    local_offset = tz.local_offset
    shift = int(round(local_offset)) if local_offset is not None else 0
    observed_local = [tz.profile[(h - shift) % 24] for h in range(24)] if tz.profile else []
    return {
        "label": tz.label if local_offset is not None else None,
        "offset": local_offset,
        "activity_offset": tz.offset,
        "activity_label": tz.activity_label if tz.offset is not None else None,
        "confidence": tz.confidence,
        "signal": tz.signal,
        "range": [tz.low, tz.high],
        "range_label": tz.range_label,
        "quiet": list(tz.quiet) if tz.quiet else None,
        "peak": list(tz.peak) if tz.peak else None,
        "country": tz.country,
        "country_name": geo.country_name(tz.country, lang),
        "region": tz.region,
        "region_name": geo.region_name(tz.country, tz.region),
        "country_offsets": tz.country_offsets,
        "country_match": tz.country_match,
        "corroboration": tz.corroboration,
        "friends": None
        if tz.friends_country is None
        else {
            "country": tz.friends_country,
            "country_name": geo.country_name(tz.friends_country, lang),
            "share": _r(tz.friends_share, 3),
            "total": tz.friends_total,
            "offsets": tz.friends_offsets,
            "match": tz.friends_match,
        },
        "regions": geo.regions_for_offset(local_offset, tz.reference_ts, lang=lang) if local_offset is not None else [],
        "distribution": [{"offset": o, "p": _r(p, 4)} for o, p in sorted(tz.distribution.items())],
        "observed_local": [_r(v, 3) for v in observed_local],
        "expected_local": list(TEMPLATE),
        "sources": [
            {
                "key": s.key,
                "samples": s.samples,
                "best": s.best,
                "stability": _r(s.agreement, 3),
                "usable": s.usable,
                "reason": s.reason,
            }
            for s in tz.sources
        ],
        "notes": [n for n in tz.notes if " not used: " not in n],
    }


# --------------------------------------------------------------------------- #
# Day-by-day timeline, friends' countries
# --------------------------------------------------------------------------- #
def strip_kind(row: PresenceRow) -> str:
    if row.client == HIDDEN_CLIENT:
        return "hidden"
    if row.state == 0:
        return "offline"
    if row.game_id or row.game_name:
        return "game"
    if row.state in (PersonaState.AWAY, PersonaState.SNOOZE):
        return "idle"
    return "online"


def day_strips(
    rows: list[PresenceRow], gaps: list[Gap], offset_hours: float, until: float, days: int = STRIP_DAYS
) -> list[dict[str, Any]]:
    """Per calendar day (chart clock): [start_minute, end_minute, kind, label] segments.

    kinds: game | online | idle | offline | hidden (played while appearing offline) |
    untracked (tracker not watching; label = reason). Time before tracking started and
    the rest of today stay empty."""
    offset = offset_hours * 3600
    last = int((until + offset) // DAY)
    first = last - days + 1
    lo_ts = first * DAY - offset
    segs: dict[int, list[list[Any]]] = {d: [] for d in range(first, last + 1)}

    def add(a: float, b: float, kind: str, label: str | None) -> None:
        t, stop = max(a, lo_ts) + offset, min(b, until) + offset
        while t < stop:
            day = int(t // DAY)
            end = min(stop, (day + 1) * DAY)
            if day in segs:
                segs[day].append([(t - day * DAY) / 60, (end - day * DAY) / 60, kind, label])
            t = end

    for row in rows:
        kind = strip_kind(row)
        add(row.started_at, row.ended_at, kind, row.game_name if kind in ("game", "hidden") else None)
    for g in gaps:
        add(g.start, g.end, "untracked", g.reason)
    out = []
    for day in range(first, last + 1):
        merged: list[list[Any]] = []
        for seg in sorted(segs[day], key=lambda x: (x[0], x[1])):
            prev = merged[-1] if merged else None
            if prev and prev[2] == seg[2] and prev[3] == seg[3] and seg[0] - prev[1] <= 1.0:
                prev[1] = max(prev[1], seg[1])
            else:
                merged.append(seg)
        out.append(
            {
                "date": day_label(day),
                "weekday": weekday_of(day),
                "segments": [[round(a, 1), round(b, 1), k, label] for a, b, k, label in merged if b > a],
            }
        )
    while out and not out[0]["segments"]:
        out.pop(0)  # days before tracking started
    return out


def friend_countries_json(counts: dict[str, Any] | None, lang: str = "en", top: int = 8) -> dict[str, Any] | None:
    if not counts:
        return None
    countries = [(str(k), int(v)) for k, v in (counts.get("countries") or {}).items() if v]
    total = sum(v for _, v in countries)
    if total < 3:
        return None
    countries.sort(key=lambda kv: (-kv[1], kv[0]))
    items = [{"code": c, "name": geo.country_name(c, lang) or c, "count": n, "share": _r(n / total, 3)} for c, n in countries[:top]]
    rest = sum(n for _, n in countries[top:])
    if rest:
        items.append({"code": None, "name": None, "count": rest, "share": _r(rest / total, 3)})
    return {
        "items": items,
        "with_country": total,
        "checked": int(counts.get("checked") or 0),
        "friends": int(counts.get("friends") or counts.get("checked") or 0),
    }

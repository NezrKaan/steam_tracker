"""Everything the analyses know about one profile, gathered in one place.

The report, the engine, the web API and the CLI all estimate timezones and activity from
the same inputs, so they use this module instead of each reading the database their own
way. It adds what the raw presence rows cannot tell on their own:

* hidden play - playtime earned while the profile appeared offline, written into the
  presence rows so it counts as active time everywhere;
* untracked periods - stretches the tracker did not watch, with the reason when known
  (stopped, Steam unreachable). They stay unknown and never count as offline;
* extra timing evidence - achievement unlocks, "last played" times and friendship times;
* corroboration - region and the aggregate country counts of the friend list.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from .analysis.hidden import HIDDEN_CLIENT, HiddenPlay, apply_hidden, detect_hidden_play, untracked_periods
from .analysis.timezone import TimezoneEstimate, estimate_timezone
from .analysis.together import Partner, partners
from .database import Database, PresenceRow

DAY = 86400
LOOKBACK = 6 * 3600  # hidden play is detected from slightly before the analysed window


@dataclass(frozen=True)
class Gap:
    start: float
    end: float
    reason: str  # stopped | unreachable | unknown

    @property
    def seconds(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        return {"start": self.start, "end": self.end, "reason": self.reason}


@dataclass
class Evidence:
    steamid: str
    since: float
    until: float
    observed: list[PresenceRow] = field(default_factory=list)  # presence as tracked
    rows: list[PresenceRow] = field(default_factory=list)  # presence with hidden play written in
    hidden: list[HiddenPlay] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    points: dict[str, list[float]] = field(default_factory=dict)
    country: str | None = None
    region: str | None = None
    friend_countries: dict[str, Any] | None = None

    @property
    def hidden_seconds(self) -> float:
        return sum(h.seconds for h in self.hidden)

    @property
    def untracked_seconds(self) -> float:
        return sum(g.seconds for g in self.gaps)

    def estimate(self, iterations: int = 200, reference_ts: float | None = None) -> TimezoneEstimate:
        return estimate_timezone(
            self.rows,
            self.points,
            country=self.country,
            region=self.region,
            friend_countries=self.friend_countries,
            reference_ts=reference_ts,
            iterations=iterations,
        )


def activity_points(db: Database, steamid: str) -> dict[str, list[float]]:
    """Timing evidence by timezone source: achievements, last_played and friends."""
    points: dict[str, list[float]] = {}
    for source, at in db.activity_points(steamid):
        points.setdefault("achievements" if source == "achievement" else source, []).append(at)
    friends = db.get_snapshot(steamid, "friends")
    if friends and not friends[0].get("private"):
        stamps = [float(v) for v in (friends[0].get("friends") or {}).values() if v]
        if stamps:
            points["friends"] = stamps
    return points


def friend_times(friends: dict[str, Any] | None) -> list[float]:
    if not friends or friends.get("private"):
        return []
    return [float(v) for v in (friends.get("friends") or {}).values() if v]


def detect_hidden(
    db: Database, steamid: str, rows: Sequence[PresenceRow], since: float, names: dict[int, str] | None = None
) -> list[HiddenPlay]:
    """Hidden play for `rows` (which should start a little before `since`)."""
    playtime = db.playtime_log(steamid, since=since - LOOKBACK)
    if len(playtime) < 2 and not rows:
        return []
    checks = db.library_checks(steamid, since=since - LOOKBACK - 31 * DAY)
    unlocks = [(ref, at) for ref, at in db.activity_point_refs(steamid, "achievement", since=since - LOOKBACK)]
    last_played = db.activity_point_refs(steamid, "last_played", since=since - LOOKBACK)
    if names is None:
        names = library_names(db, steamid)
    return detect_hidden_play(rows, playtime, checks, unlocks, last_played, names)


def library_names(db: Database, steamid: str) -> dict[int, str]:
    library = db.get_snapshot(steamid, "library")
    games = (library[0].get("games") or {}) if library and isinstance(library[0], dict) else {}
    return {int(appid): str(entry[0]) for appid, entry in games.items() if str(appid).isdigit() and entry}


def classify_gaps(
    periods: Iterable[tuple[float, float]],
    runs: Sequence[tuple[float, float]],
    gap_events: Sequence[dict[str, Any]],
    runs_since: float | None,
) -> list[Gap]:
    """Attach a reason to each untracked period.

    A gap event written by the engine (restart after downtime, Steam outage) names the
    reason directly. Otherwise, a period with no tracker run at all means the tracker was
    stopped, as long as runs were being recorded at the time."""
    marked = []
    for ev in gap_events:
        data = ev.get("data") or {}
        if "start" in data and "end" in data:
            marked.append((float(data["start"]), float(data["end"]), str(data.get("reason") or "unknown")))
    out = []
    for a, b in periods:
        reason = None
        best = 0.0
        for c, d, why in marked:
            overlap = min(b, d) - max(a, c)
            if overlap > best:
                best, reason = overlap, why
        if reason is None and runs_since is not None and a >= runs_since:
            inside = [(c, d) for c, d in runs if min(b, d) - max(a, c) > 60]
            reason = "stopped" if not inside else "unknown"
        out.append(Gap(a, b, reason or "unknown"))
    return out


def gather(
    db: Database,
    steamid: str,
    *,
    since: float,
    until: float,
    country: str | None = None,
    region: str | None = None,
    points: dict[str, list[float]] | None = None,
    hidden: bool = True,
    gaps: bool = True,
) -> Evidence:
    """Collect the evidence for [since, until]. `points` adds live timing evidence (for
    example from a one-off report) to what is stored."""
    ev = Evidence(steamid=steamid, since=since, until=until, country=country, region=region)
    raw = [r for r in db.presence(steamid, since=since - LOOKBACK) if r.client != HIDDEN_CLIENT]
    ev.observed = [r for r in raw if r.ended_at >= since]
    if hidden:
        ev.hidden = [h for h in detect_hidden(db, steamid, raw, since) if h.end > since and h.start < until]
    ev.rows = apply_hidden(ev.observed, ev.hidden) if ev.hidden else list(ev.observed)

    stored = activity_points(db, steamid)
    for key, values in (points or {}).items():
        stored.setdefault(key, []).extend(values)
    ev.points = {k: sorted(set(v)) for k, v in stored.items() if v}

    snap = db.get_snapshot(steamid, "friend_countries")
    ev.friend_countries = snap[0] if snap and isinstance(snap[0], dict) else None

    if gaps and ev.observed:
        first = min(r.started_at for r in ev.observed)
        start = max(since, first)
        periods = untracked_periods(ev.observed, start, until)
        if periods:
            runs = db.runs(since=start)
            first_run = db.first_run_at()
            ev.gaps = classify_gaps(periods, runs, db.events(steamid, kinds=["gap"], limit=500), first_run)
    return ev


def hidden_only(rows: Iterable[PresenceRow]) -> list[PresenceRow]:
    return [r for r in rows if r.client == HIDDEN_CLIENT]


def friend_ids(db: Database, steamid: str) -> set[str]:
    snap = db.get_snapshot(steamid, "friends")
    if not snap or snap[0].get("private"):
        return set()
    return set((snap[0].get("friends") or {}).keys())


@dataclass
class Social:
    """What is needed to find who played with whom, loaded once for a set of profiles."""

    names: dict[str, str]
    rows: dict[str, list[PresenceRow]]
    sightings: list[dict[str, Any]]
    friends: dict[str, set[str]]

    @classmethod
    def load(cls, db: Database, steamids: Sequence[str], since: float) -> Social:
        ids = list(dict.fromkeys(steamids))
        names = {}
        for sid in ids:
            stored = db.get_profile(sid)
            names[sid] = str(stored[0].get("personaname") or sid) if stored else sid
        return cls(
            names=names,
            rows={sid: db.presence(sid, since=since) for sid in ids},
            sightings=db.lobby_sightings(ids, since=since),
            friends={sid: friend_ids(db, sid) for sid in ids},
        )

    def partners(self, steamid: str, among: Iterable[str] | None = None) -> list[Partner]:
        others = {sid: self.names[sid] for sid in (among if among is not None else self.names) if sid != steamid}
        return partners(steamid, others, self.rows, self.sightings, self.friends)


def tracked_partners(db: Database, steamid: str, targets: Sequence[str], since: float) -> list[Partner]:
    """Other tracked profiles this one played with (same lobby/server, or friends in the same game)."""
    return Social.load(db, [steamid, *targets], since).partners(steamid)

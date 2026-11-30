"""Activity statistics from presence intervals, game sessions and library snapshots."""
from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from ..database import PresenceRow, SessionRow
from ..models import PersonaState

HOUR = 3600
DAY = 86400
MERGE_GAP = 180  # seconds; adjacent online intervals closer than this form one streak
TRACKED_DAY = 12 * HOUR  # a day counts as tracked when at least this much of it was observed
ACTIVE_DAY = 600  # ... and as active with at least this much time online


def iter_hour_segments(start: float, end: float, offset_seconds: float = 0.0) -> Iterator[tuple[int, int, float]]:
    """Split [start, end) into (day_index, hour, seconds) pieces in a fixed-offset clock."""
    t = start + offset_seconds
    stop = end + offset_seconds
    while t < stop:
        index = int(t // HOUR)
        seg_end = min(stop, (index + 1) * HOUR)
        yield index // 24, index % 24, seg_end - t
        t = seg_end


def weekday_of(day_index: int) -> int:
    """Monday=0 for a day index counted from 1970-01-01 (a Thursday)."""
    return (day_index + 3) % 7


@dataclass
class HourGrid:
    """7x24 accumulators (weekday x hour) in a fixed-offset clock."""

    covered: list[list[float]] = field(default_factory=lambda: [[0.0] * 24 for _ in range(7)])
    active: list[list[float]] = field(default_factory=lambda: [[0.0] * 24 for _ in range(7)])
    online: list[list[float]] = field(default_factory=lambda: [[0.0] * 24 for _ in range(7)])

    def hourly(self, kind: str = "online", min_cover: float = 300.0) -> list[float | None]:
        source = self.online if kind == "online" else self.active
        out: list[float | None] = []
        for hour in range(24):
            cov = sum(self.covered[d][hour] for d in range(7))
            val = sum(source[d][hour] for d in range(7))
            out.append(val / cov if cov >= min_cover else None)
        return out

    def matrix(self, kind: str = "online", min_cover: float = 300.0) -> list[list[float | None]]:
        source = self.online if kind == "online" else self.active
        return [
            [
                source[d][h] / self.covered[d][h] if self.covered[d][h] >= min_cover else None
                for h in range(24)
            ]
            for d in range(7)
        ]

    def weekday_hours(self) -> list[float | None]:
        """Average online hours per observed day, by weekday."""
        out: list[float | None] = []
        for d in range(7):
            cov = sum(self.covered[d])
            out.append(sum(self.online[d]) / cov * 24 if cov >= 6 * HOUR else None)
        return out


def hour_grid(rows: Iterable[PresenceRow], offset_hours: float = 0.0) -> HourGrid:
    grid = HourGrid()
    offset = offset_hours * HOUR
    for row in rows:
        state = PersonaState.parse(row.state)
        weight = state.activity_weight
        online = state.is_online
        for day, hour, secs in iter_hour_segments(row.started_at, row.ended_at, offset):
            wd = weekday_of(day)
            grid.covered[wd][hour] += secs
            grid.active[wd][hour] += secs * weight
            if online:
                grid.online[wd][hour] += secs
    return grid


def online_seconds(rows: Iterable[PresenceRow], start: float, end: float) -> float:
    total = 0.0
    for row in rows:
        if row.state == 0:
            continue
        lo = max(start, row.started_at)
        hi = min(end, row.ended_at)
        if hi > lo:
            total += hi - lo
    return total


@dataclass
class ActivitySummary:
    first_seen: float | None = None
    last_seen: float | None = None
    observed: float = 0.0
    span: float = 0.0
    online: float = 0.0
    active: float = 0.0
    in_game: float = 0.0
    clients: dict[str, float] = field(default_factory=dict)
    states: dict[int, float] = field(default_factory=dict)
    games: list[tuple[str, float]] = field(default_factory=list)
    longest_online: float = 0.0
    longest_online_start: float | None = None
    active_days: int = 0
    observed_days: int = 0

    @property
    def coverage(self) -> float:
        return self.observed / self.span if self.span > 0 else 0.0

    @property
    def days(self) -> float:
        return self.observed / DAY

    def per_day(self, seconds: float) -> float:
        return seconds / self.days if self.days >= 0.25 else 0.0


def summarize_presence(rows: Sequence[PresenceRow], offset_hours: float = 0.0) -> ActivitySummary:
    summary = ActivitySummary()
    if not rows:
        return summary
    rows = sorted(rows, key=lambda r: r.started_at)
    summary.first_seen = rows[0].started_at
    summary.last_seen = max(r.ended_at for r in rows)
    summary.span = max(0.0, summary.last_seen - summary.first_seen)

    games: dict[str, float] = defaultdict(float)
    clients: dict[str, float] = defaultdict(float)
    states: dict[int, float] = defaultdict(float)
    online_by_day: dict[int, float] = defaultdict(float)
    observed_by_day: dict[int, float] = defaultdict(float)

    streak_start: float | None = None
    streak_end: float | None = None
    offset = offset_hours * HOUR

    for row in rows:
        duration = row.duration
        summary.observed += duration
        state = PersonaState.parse(row.state)
        states[int(state)] += duration
        summary.active += duration * state.activity_weight
        for day, _hour, secs in iter_hour_segments(row.started_at, row.ended_at, offset):
            observed_by_day[day] += secs
            if state.is_online:
                online_by_day[day] += secs
        if state.is_online:
            summary.online += duration
            if row.client:
                clients[row.client] += duration
            if row.game_id or row.game_name:
                summary.in_game += duration
                games[row.game_name or f"App {row.game_id}"] += duration
            if streak_end is not None and row.started_at - streak_end <= MERGE_GAP:
                streak_end = max(streak_end, row.ended_at)
            else:
                streak_start, streak_end = row.started_at, row.ended_at
            if streak_start is not None and streak_end - streak_start > summary.longest_online:
                summary.longest_online = streak_end - streak_start
                summary.longest_online_start = streak_start
        else:
            if duration > MERGE_GAP:
                streak_start = streak_end = None

    summary.games = sorted(games.items(), key=lambda kv: kv[1], reverse=True)
    summary.clients = dict(sorted(clients.items(), key=lambda kv: kv[1], reverse=True))
    summary.states = dict(states)
    summary.observed_days = sum(1 for v in observed_by_day.values() if v >= TRACKED_DAY)
    # counted over the same days as observed_days, so "active / observed" never exceeds 100 %
    summary.active_days = sum(
        1 for day, v in online_by_day.items() if v >= ACTIVE_DAY and observed_by_day.get(day, 0) >= TRACKED_DAY
    )
    return summary


@dataclass
class SessionSummary:
    count: int = 0
    complete: int = 0
    total: float = 0.0
    mean: float = 0.0
    median: float = 0.0
    longest: float = 0.0
    longest_game: str | None = None
    longest_start: float | None = None
    per_game: list[tuple[str, float, int]] = field(default_factory=list)
    ongoing: str | None = None


def summarize_sessions(
    sessions: Sequence[SessionRow], *, now: float, last_seen: float | None = None, max_open_age: float = 900
) -> SessionSummary:
    out = SessionSummary()
    durations: list[float] = []
    per_game: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    for s in sessions:
        if s.ended_at is not None:
            duration = float(s.duration if s.duration is not None else s.ended_at - s.started_at)
            if s.start_observed:
                durations.append(duration)
        else:
            end = last_seen if last_seen is not None else now
            if now - end > max_open_age:
                continue  # stale open session from a tracker that is no longer running
            duration = max(0.0, end - s.started_at)
            out.ongoing = s.game_name
        out.count += 1
        out.total += duration
        bucket = per_game[s.game_name]
        bucket[0] += duration
        bucket[1] += 1
        if duration > out.longest:
            out.longest = duration
            out.longest_game = s.game_name
            out.longest_start = s.started_at
    if durations:
        out.complete = len(durations)
        out.mean = statistics.fmean(durations)
        out.median = statistics.median(durations)
    out.per_game = sorted(
        ((name, v[0], int(v[1])) for name, v in per_game.items()), key=lambda t: t[1], reverse=True
    )
    return out


# --------------------------------------------------------------------------- #
# Time series for charts
# --------------------------------------------------------------------------- #
_EPOCH_DATE = date(1970, 1, 1)


def day_label(day_index: int) -> str:
    return (_EPOCH_DATE + timedelta(days=day_index)).isoformat()


@dataclass
class DayStats:
    day: int  # days since 1970-01-01 in the chosen clock
    observed: float = 0.0
    online: float = 0.0
    in_game: float = 0.0
    active: float = 0.0

    @property
    def date(self) -> str:
        return day_label(self.day)

    @property
    def weekday(self) -> int:
        return weekday_of(self.day)


def daily_series(rows: Sequence[PresenceRow], offset_hours: float = 0.0) -> list[DayStats]:
    """Observed / online / in-game seconds per calendar day (fixed-offset clock), gaps filled."""
    days: dict[int, DayStats] = {}
    offset = offset_hours * HOUR
    for row in rows:
        state = PersonaState.parse(row.state)
        in_game = state.is_online and bool(row.game_id or row.game_name)
        for day, _hour, secs in iter_hour_segments(row.started_at, row.ended_at, offset):
            d = days.get(day)
            if d is None:
                d = days[day] = DayStats(day)
            d.observed += secs
            d.active += secs * state.activity_weight
            if state.is_online:
                d.online += secs
                if in_game:
                    d.in_game += secs
    if not days:
        return []
    first, last = min(days), max(days)
    return [days.get(i) or DayStats(i) for i in range(first, last + 1)]


@dataclass
class DayWindow:
    day: int
    first: float  # hours after the day start (day_start_hour), e.g. 13.5 = 18:30 for a 05:00 start
    last: float
    online: float  # seconds
    first_open: bool = False  # the tracker was not watching right before `first`: may have started earlier
    last_open: bool = False  # ... right after `last`: may have stayed online longer

    @property
    def date(self) -> str:
        return day_label(self.day)


def _watched_at(coverage: Sequence[tuple[float, float]], t: float) -> bool:
    lo, hi = 0, len(coverage)
    while lo < hi:
        mid = (lo + hi) // 2
        if coverage[mid][1] < t:
            lo = mid + 1
        else:
            hi = mid
    return lo < len(coverage) and coverage[lo][0] <= t <= coverage[lo][1]


def coverage_of(rows: Iterable[PresenceRow], gap: float = MERGE_GAP) -> list[tuple[float, float]]:
    spans: list[list[float]] = []
    for r in sorted(rows, key=lambda x: x.started_at):
        if spans and r.started_at - spans[-1][1] <= gap:
            spans[-1][1] = max(spans[-1][1], r.ended_at)
        else:
            spans.append([r.started_at, r.ended_at])
    return [(a, b) for a, b in spans]


def first_online(rows: Sequence[PresenceRow], start: float, end: float) -> tuple[float, bool] | None:
    """When they first came online in [start, end), and whether the tracker saw it happen.

    False means they were already online when tracking resumed, so they came online at that
    time or earlier. None when they were not online in the window, or when its first online
    stretch is carried over from before `start` (a late night that ran past midnight): the
    day's online time then started the day before and there is no clean "first online today".
    Pass rows from a while before `start` so such a stretch is recognised."""
    stretch: list[float] | None = None
    for row in sorted(rows, key=lambda r: r.started_at):
        if row.state == 0 or row.ended_at <= row.started_at:
            continue
        if row.started_at >= end:
            break
        if stretch and row.started_at - stretch[1] <= MERGE_GAP:
            stretch[1] = max(stretch[1], row.ended_at)
            continue
        if stretch and stretch[1] > start:
            return None  # the first stretch reaching into the window began before it
        if row.started_at >= start:
            return row.started_at, _watched_at(coverage_of(rows), row.started_at - 1)
        stretch = [row.started_at, row.ended_at]
    return None


def daily_windows(
    rows: Sequence[PresenceRow], offset_hours: float = 0.0, day_start_hour: int = 5, min_online: float = 600
) -> list[DayWindow]:
    """First time online and last time online per 'player day' (05:00 to 05:00 by default).

    A day's window is built from the online stretches that *start* in it, so a session that
    runs past midnight - or past 05:00 for a night owl - belongs to the evening it started and
    does not make the next day look like it began at 05:00.

    An end is "open" when the tracker was not watching on the other side of it (stopped or
    unreachable): the real first/last online time is unknown there."""
    shift = offset_hours * HOUR - day_start_hour * HOUR
    coverage = coverage_of(rows)
    online: dict[int, float] = defaultdict(float)
    stretches: list[list[float]] = []
    for row in sorted(rows, key=lambda r: r.started_at):
        if row.state == 0 or row.ended_at <= row.started_at:
            continue
        if stretches and row.started_at - stretches[-1][1] <= MERGE_GAP:
            stretches[-1][1] = max(stretches[-1][1], row.ended_at)
        else:
            stretches.append([row.started_at, row.ended_at])
        t, end = row.started_at + shift, row.ended_at + shift
        while t < end:
            day = int(t // DAY)
            seg_end = min(end, (day + 1) * DAY)
            online[day] += seg_end - t
            t = seg_end
    windows: dict[int, list[Any]] = {}
    for start, end in stretches:
        day = int((start + shift) // DAY)
        w = windows.setdefault(day, [float("inf"), 0.0, False, False])
        first = (start + shift - day * DAY) / HOUR
        last = min(24.0, (end + shift - day * DAY) / HOUR)
        if first < w[0]:
            w[0], w[2] = first, not _watched_at(coverage, start - 1)
        if last > w[1]:
            w[1], w[3] = last, not _watched_at(coverage, end + 1)
    return [
        DayWindow(day, w[0], w[1], online[day], first_open=w[2], last_open=w[3])
        for day, w in sorted(windows.items())
        if online.get(day, 0.0) >= min_online
    ]


@dataclass
class TypicalDay:
    first: float  # median first time online to the quarter hour, hours after 00:00 (may exceed 24)
    last: float  # median last time online, same clock and rounding
    spread: float | None  # half the interquartile range of the last times, in hours
    days: int


def typical_day(windows: Sequence[DayWindow], min_days: int = 4) -> TypicalDay | None:
    """When they usually come online and log off, from the ends the tracker actually saw:
    a day cut short by downtime says nothing about bedtime."""
    firsts = [w.first for w in windows if not w.first_open]
    lasts = [w.last for w in windows if not w.last_open]
    if len(firsts) < min_days or len(lasts) < min_days:
        return None
    spread = None
    if len(lasts) >= 6:
        q = statistics.quantiles(lasts, n=4)
        spread = (q[2] - q[0]) / 2
    # windows count hours from the 05:00 day start; typical times are given to the quarter hour
    return TypicalDay(
        round_quarter(statistics.median(firsts) + 5),
        round_quarter(statistics.median(lasts) + 5),
        spread,
        min(len(firsts), len(lasts)),
    )


def round_quarter(hour: float) -> float:
    return round(hour * 4) / 4


def split_by_day(intervals: Iterable[tuple[float, float]], shift_seconds: float) -> dict[int, list[tuple[float, float]]]:
    """[start, end) intervals cut at day boundaries of a shifted clock, as hours of the day."""
    out: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for a, b in intervals:
        t, stop = a + shift_seconds, b + shift_seconds
        while t < stop:
            day = int(t // DAY)
            end = min(stop, (day + 1) * DAY)
            out[day].append(((t - day * DAY) / HOUR, (end - day * DAY) / HOUR))
            t = end
    return dict(out)


SESSION_BUCKETS = ((0, 15 * 60), (15 * 60, 30 * 60), (30 * 60, HOUR), (HOUR, 2 * HOUR), (2 * HOUR, 4 * HOUR), (4 * HOUR, None))


def session_histogram(sessions: Sequence[SessionRow]) -> list[int]:
    counts = [0] * len(SESSION_BUCKETS)
    for s in sessions:
        if s.ended_at is None or not s.start_observed:
            continue
        duration = float(s.duration if s.duration is not None else s.ended_at - s.started_at)
        for i, (lo, hi) in enumerate(SESSION_BUCKETS):
            if duration >= lo and (hi is None or duration < hi):
                counts[i] += 1
                break
    return counts


def playtime_daily(samples: Sequence[dict], offset_hours: float = 0.0) -> dict[int, float]:
    """Minutes of play per day from library playtime counters (delta between snapshots)."""
    per_day: dict[int, float] = defaultdict(float)
    previous: dict[int, tuple[float, int]] = {}
    for sample in sorted(samples, key=lambda s: (s["appid"], s["at"])):
        appid = sample["appid"]
        if appid in previous:
            _at, minutes = previous[appid]
            delta = sample["minutes"] - minutes
            if 0 < delta < 24 * 60:
                day = int((sample["at"] + offset_hours * HOUR) // DAY)
                per_day[day] += delta
        previous[appid] = (sample["at"], sample["minutes"])
    return dict(per_day)


# --------------------------------------------------------------------------- #
# Library
# --------------------------------------------------------------------------- #
@dataclass
class LibraryGame:
    appid: int
    name: str
    minutes: int
    minutes_2weeks: int
    last_played: int
    platform_minutes: dict[str, int]
    has_stats: bool


@dataclass
class LibrarySummary:
    count: int = 0
    played: int = 0
    minutes: int = 0
    minutes_2weeks: int = 0
    platforms: dict[str, int] = field(default_factory=dict)
    top: list[LibraryGame] = field(default_factory=list)
    recent: list[LibraryGame] = field(default_factory=list)
    last_played: LibraryGame | None = None


def library_games(snapshot: dict[str, Any] | None) -> list[LibraryGame]:
    if not snapshot or not isinstance(snapshot.get("games"), dict):
        return []
    games = []
    for appid, entry in snapshot["games"].items():
        name, forever, two_weeks, last, win, mac, linux, deck, has_stats = (list(entry) + [0] * 9)[:9]
        games.append(
            LibraryGame(
                appid=int(appid),
                name=str(name or f"App {appid}"),
                minutes=int(forever or 0),
                minutes_2weeks=int(two_weeks or 0),
                last_played=int(last or 0),
                platform_minutes={
                    "Windows": int(win or 0),
                    "macOS": int(mac or 0),
                    "Linux": int(linux or 0),
                    "Steam Deck": int(deck or 0),
                },
                has_stats=bool(has_stats),
            )
        )
    return games


def summarize_library(snapshot: dict[str, Any] | None, top: int = 8) -> LibrarySummary | None:
    if not snapshot or snapshot.get("private"):
        return None
    games = library_games(snapshot)
    out = LibrarySummary(count=int(snapshot.get("count") or len(games)))
    platforms: dict[str, int] = defaultdict(int)
    for g in games:
        out.minutes += g.minutes
        out.minutes_2weeks += g.minutes_2weeks
        if g.minutes > 0:
            out.played += 1
        for name, minutes in g.platform_minutes.items():
            platforms[name] += minutes
    out.platforms = {k: v for k, v in sorted(platforms.items(), key=lambda kv: kv[1], reverse=True) if v > 0}
    out.top = sorted(games, key=lambda g: g.minutes, reverse=True)[:top]
    out.recent = sorted(
        (g for g in games if g.minutes_2weeks > 0), key=lambda g: g.minutes_2weeks, reverse=True
    )[:top]
    played = [g for g in games if g.last_played > 0]
    out.last_played = max(played, key=lambda g: g.last_played) if played else None
    return out

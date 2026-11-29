"""Synthetic but realistic activity generators for tests."""
from __future__ import annotations

import random
from dataclasses import dataclass

from steam_tracker.database import PresenceRow

DAY = 86400
HOUR = 3600
# 2026-01-05 00:00 UTC (a Monday)
EPOCH = 1767571200


@dataclass
class Person:
    utc_offset: float  # hours
    sleep_start: float = 0.5  # local hour (24h clock, may exceed 24)
    sleep_hours: float = 7.5
    works: bool = True
    always_on: bool = False  # leaves the Steam client running 24/7 (Away/Snooze while idle)


def _local_day_segments(person: Person, rng: random.Random, weekday: int) -> list[tuple[float, float, int, bool]]:
    """(start_hour, end_hour, state, in_game) segments covering a local day [0, 24)."""
    segments: list[tuple[float, float, int, bool]] = []
    sleep_start = person.sleep_start + rng.uniform(-0.75, 0.75)
    sleep_end = sleep_start + person.sleep_hours + rng.uniform(-0.75, 0.75)
    weekend = weekday >= 5
    busy_from, busy_to = (9.0, 17.5) if person.works and not weekend else (None, None)

    t = 0.0
    while t < 24:
        step = rng.uniform(0.25, 1.0)
        end = min(24.0, t + step)
        mid = (t + end) / 2
        asleep = (sleep_start <= mid < sleep_end) or (sleep_start <= mid + 24 < sleep_end) or (
            sleep_start - 24 <= mid < sleep_end - 24
        )
        busy = busy_from is not None and busy_from <= mid < busy_to
        if asleep:
            state = 4 if person.always_on else 0
            game = False
        elif busy:
            state = 0 if rng.random() < 0.85 else 1
            game = False
            if person.always_on and state == 0:
                state = 3
        else:
            evening = mid >= 18 or mid < 2
            p_online = 0.85 if evening else 0.45
            if rng.random() < p_online:
                state = 1 if rng.random() < 0.85 else 3
                game = state == 1 and rng.random() < 0.7
            else:
                state = 3 if person.always_on else 0
                game = False
        segments.append((t, end, state, game))
        t = end
    return segments


def presence_rows(person: Person, days: int, *, seed: int = 7, steamid: str = "76561197960287930") -> list[PresenceRow]:
    rng = random.Random(seed)
    rows: list[PresenceRow] = []
    next_id = 1
    for d in range(days):
        weekday = d % 7
        local_midnight = EPOCH + d * DAY
        for start_h, end_h, state, game in _local_day_segments(person, rng, weekday):
            start = local_midnight + start_h * HOUR - person.utc_offset * HOUR
            end = local_midnight + end_h * HOUR - person.utc_offset * HOUR
            rows.append(
                PresenceRow(
                    id=next_id,
                    steamid=steamid,
                    state=state,
                    game_id="730" if game else None,
                    game_name="Counter-Strike 2" if game else None,
                    client="desktop" if state else None,
                    started_at=start,
                    ended_at=end,
                    is_open=False,
                )
            )
            next_id += 1
    return rows


def activity_points(person: Person, count: int, *, seed: int = 11) -> list[float]:
    """Point events (e.g. achievement unlocks) drawn from the person's active hours."""
    rng = random.Random(seed)
    rows = presence_rows(person, max(30, count // 5 + 1), seed=seed)
    active = [r for r in rows if r.state == 1]
    points = []
    for _ in range(count):
        r = rng.choice(active)
        points.append(rng.uniform(r.started_at, r.ended_at))
    return points

"""Timezone estimation from *when* a player is active.

Method
------
1. Build a 24-hour activity profile in UTC for each evidence source:
   * presence      - time-weighted activity from live tracking (Online counts fully,
                     Away/Snooze barely, Offline not at all), normalised by how long the
                     tracker actually observed each hour, so tracker downtime is not
                     mistaken for inactivity;
   * achievements  - achievement unlock times (bursts within 10 min collapsed);
   * last_played   - "last played" timestamps from the game library;
   * friends       - when each friendship was made. Either side may have accepted the
                     request, so this source is weighted lowest; friends often live in the
                     same timezone, which keeps it useful.
2. For every whole-hour UTC offset, correlate the profile with a typical local-time
   activity curve for PC players (quiet ~03:00-09:00, peak ~20:00-23:00).
3. Bootstrap (resample days / events) to see how stable the best offset is; sources
   are then combined, weighted by how much data each has.

Caveat: the method assumes a common sleep schedule. Someone who habitually sleeps
from 05:00 to 13:00 looks like a "normal" sleeper 2-4 hours further west, so the
estimate is a starting point rather than proof. The profile country (refined by the
state or province where Steam gives one) is used as an independent cross-check; when the
profile has no usable country, the country most of the friends list is used instead.
"""
from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..database import PresenceRow
from ..models import PersonaState
from . import geo
from .activity import iter_hour_segments

OFFSETS: tuple[int, ...] = tuple(range(-11, 13))  # +13/+14 are -11/-10 on a 24h clock

TEMPLATE: tuple[float, ...] = (
    0.62, 0.45, 0.30, 0.18, 0.10, 0.06, 0.05, 0.07, 0.12, 0.20, 0.28, 0.34,
    0.40, 0.45, 0.50, 0.55, 0.62, 0.70, 0.78, 0.86, 0.94, 1.00, 0.97, 0.82,
)

SOURCE_LABELS = {
    "presence": "Presence",
    "achievements": "Achievements",
    "last_played": "Last played",
    "friends": "Friendships",
}
SOURCE_UNITS = {"presence": "days", "achievements": "unlocks", "last_played": "games", "friends": "friendships"}
SOURCE_WEIGHTS = {"presence": 1.0, "achievements": 0.8, "last_played": 0.5, "friends": 0.35}
FULL_SAMPLES = {"presence": 10, "achievements": 250, "last_played": 120, "friends": 150}
MIN_SAMPLES = {"presence": 2, "achievements": 25, "last_played": 25, "friends": 30}
POINT_SOURCES = ("achievements", "last_played", "friends")

FRIENDS_MIN = 5  # friends with a country before their distribution is used
FRIENDS_USE_SHARE = 0.5  # the top country must hold at least this share to corroborate
FRIENDS_HIGH_SHARE = 0.75  # ... and this much to allow "high" confidence on its own

MIN_VALID_HOURS = 18
MIN_DAY_COVERAGE = 2 * 3600
PRESENCE_DAYS = 120
MAX_POINTS = 3000
BURST_WINDOW = 600
SCHEDULE_SLACK = 1  # extra hours either side for unknown sleep schedule (night owls / early birds)
QUIET_LABEL_THRESHOLD = 0.2
PEAK_LABEL_THRESHOLD = 0.8

# Template shifted into UTC for every candidate offset: local = utc + offset.
_SHIFTED = {o: [TEMPLATE[(h + o) % 24] for h in range(24)] for o in OFFSETS}


def circ_dist(a: float, b: float) -> float:
    d = abs(a - b) % 24
    return min(d, 24 - d)


def signed_delta(a: float, b: float) -> float:
    """a - b on a 24h circle, in (-12, 12]."""
    d = (a - b) % 24
    return d - 24 if d > 12 else d


@dataclass
class SourceResult:
    key: str
    samples: int
    usable: bool
    best: int | None = None
    agreement: float = 0.0
    contrast: float = 0.0
    sufficiency: float = 0.0
    distribution: dict[int, float] = field(default_factory=dict)
    profile: list[float | None] = field(default_factory=list)  # UTC, scaled to max 1
    reason: str | None = None

    @property
    def label(self) -> str:
        return SOURCE_LABELS.get(self.key, self.key)

    @property
    def unit(self) -> str:
        return SOURCE_UNITS.get(self.key, "samples")


@dataclass
class TimezoneEstimate:
    offset: int | None
    confidence: str  # high | medium | low | none  (timezone confidence)
    signal: str = "none"  # strong | moderate | weak | none  (how clear the daily rhythm is)
    local_offset: float | None = None  # offset to use for local times (country-corrected)
    basis: str = ""
    probability: float = 0.0
    low: float | None = None
    high: float | None = None
    sources: list[SourceResult] = field(default_factory=list)
    profile: list[float | None] = field(default_factory=list)
    quiet: tuple[int, int] | None = None  # (start hour UTC, length)
    peak: tuple[int, int] | None = None
    country: str | None = None
    region: str | None = None  # state/province code, when it narrowed the country's zones
    country_offsets: list[float] = field(default_factory=list)
    country_match: bool | None = None
    friends_country: str | None = None  # where most of the friends list is
    friends_share: float | None = None
    friends_total: int = 0  # friends with a country
    friends_offsets: list[float] = field(default_factory=list)
    friends_match: bool | None = None
    corroboration: str | None = None  # region | country | friends: what confirmed the offset
    regions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    reference_ts: float = 0.0
    distribution: dict[int, float] = field(default_factory=dict)  # combined P(offset)

    @property
    def label(self) -> str:
        return geo.format_offset(self.local_offset) if self.local_offset is not None else "unknown"

    @property
    def activity_label(self) -> str:
        return geo.format_offset(self.offset) if self.offset is not None else "unknown"

    @property
    def range_label(self) -> str:
        if self.low is None or self.high is None:
            return "-"
        if self.low == self.high:
            return geo.format_offset(_display(self.low))
        return f"{geo.format_offset(_display(self.low))} … {geo.format_offset(_display(self.high))}"

    @property
    def usable(self) -> bool:
        return self.local_offset is not None and self.confidence in ("high", "medium")


# --------------------------------------------------------------------------- #
# Profiles
# --------------------------------------------------------------------------- #
def presence_days(rows: Iterable[PresenceRow]) -> dict[int, tuple[list[float], list[float]]]:
    """Per UTC day: (activity-weighted seconds, observed seconds) for each hour."""
    days: dict[int, tuple[list[float], list[float]]] = {}
    for row in rows:
        weight = PersonaState.parse(row.state).activity_weight
        for day, hour, secs in iter_hour_segments(row.started_at, row.ended_at):
            act, cov = days.setdefault(day, ([0.0] * 24, [0.0] * 24))
            cov[hour] += secs
            act[hour] += secs * weight
    return days


def dedupe_bursts(timestamps: Iterable[float], window: float = BURST_WINDOW) -> list[float]:
    kept: list[float] = []
    for ts in sorted(t for t in timestamps if t and t > 0):
        if not kept or ts - kept[-1] >= window:
            kept.append(ts)
    return kept


def _hist(timestamps: Sequence[float]) -> list[float]:
    counts = [0.0] * 24
    for ts in timestamps:
        counts[int(ts // 3600) % 24] += 1
    return counts


def _smooth(values: Sequence[float]) -> list[float]:
    n = len(values)
    return [0.25 * values[(i - 1) % n] + 0.5 * values[i] + 0.25 * values[(i + 1) % n] for i in range(n)]


def _ratio(act: Sequence[float], cov: Sequence[float], min_cov: float = 900.0) -> list[float | None]:
    return [a / c if c >= min_cov else None for a, c in zip(act, cov)]


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 3:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = syy = sxy = 0.0
    for x, y in zip(xs, ys):
        dx, dy = x - mx, y - my
        sxx += dx * dx
        syy += dy * dy
        sxy += dx * dy
    if sxx <= 1e-12 or syy <= 1e-12:
        return 0.0
    return sxy / math.sqrt(sxx * syy)


def offset_scores(profile: Sequence[float | None]) -> dict[int, float]:
    valid = [h for h in range(24) if profile[h] is not None]
    if len(valid) < MIN_VALID_HOURS:
        return {}
    xs = [float(profile[h]) for h in valid]  # type: ignore[arg-type]
    return {o: _pearson(xs, [_SHIFTED[o][h] for h in valid]) for o in OFFSETS}


def _best(scores: dict[int, float]) -> int | None:
    if not scores:
        return None
    return max(scores, key=lambda o: (scores[o], -abs(o)))


def contrast(profile: Sequence[float | None], window: int = 6) -> float:
    """1 - (quietest `window`-hour mean / overall mean). ~0 = flat, ~1 = clear daily rhythm."""
    valid = [v for v in profile if v is not None]
    if len(valid) < MIN_VALID_HOURS:
        return 0.0
    mean = sum(valid) / len(valid)
    if mean <= 0:
        return 0.0
    quiet = None
    for start in range(24):
        chunk = [profile[(start + i) % 24] for i in range(window)]
        if any(v is None for v in chunk):
            continue
        avg = sum(chunk) / window  # type: ignore[arg-type]
        quiet = avg if quiet is None else min(quiet, avg)
    if quiet is None:
        return 0.0
    return max(0.0, min(1.0, 1.0 - quiet / mean))


def _scaled(profile: Sequence[float | None]) -> list[float | None]:
    top = max((v for v in profile if v is not None), default=0.0)
    if top <= 0:
        return [None if v is None else 0.0 for v in profile]
    return [None if v is None else v / top for v in profile]


def _window(profile: Sequence[float | None], *, quiet: bool) -> tuple[int, int] | None:
    """The longest stretch of quiet (near the min) or peak (near the max) hours, as (start, length).

    Every hour within 20% of the min (quiet) or of the max (peak) qualifies; the longest
    contiguous run of them wins, ties go to the more extreme run. Unobserved hours (None)
    break a run. Anchoring on the single lowest/highest hour instead would label one stray
    hour (say 01:00 at 90%) as "most active" while a whole evening sits at 88%.
    """
    valid = [(h, v) for h, v in enumerate(profile) if v is not None]
    if len(valid) < MIN_VALID_HOURS:
        return None
    lo = min(v for _, v in valid)
    hi = max(v for _, v in valid)
    if hi - lo <= 1e-9:
        return None
    if quiet:
        limit = lo + QUIET_LABEL_THRESHOLD * (hi - lo)
        flags = [v is not None and v <= limit for v in profile]
        max_len = 14
    else:
        limit = lo + PEAK_LABEL_THRESHOLD * (hi - lo)
        flags = [v is not None and v >= limit for v in profile]
        max_len = 8
    sign = 1.0 if quiet else -1.0  # lower score = better: low values for quiet, high for peak

    def score(start: int, length: int) -> float:
        return sign * sum(profile[(start + i) % 24] for i in range(length)) / length  # type: ignore[misc]

    best: tuple[int, float, int] | None = None  # (-length, score, start)
    for start in range(24):
        if not flags[start] or flags[(start - 1) % 24]:
            continue  # not the first hour of a run (hi > limit, so every run has a first hour)
        length = 1
        while length < 24 and flags[(start + length) % 24]:
            length += 1
        if length > max_len:  # keep the most extreme max_len hours of a long run
            start = min(((start + k) % 24 for k in range(length - max_len + 1)), key=lambda s: score(s, max_len))
            length = max_len
        key = (-length, score(start, length), start)
        if best is None or key < best:
            best = key
    if best is None:
        return None
    return best[2], -best[0]


# --------------------------------------------------------------------------- #
# Per-source estimation
# --------------------------------------------------------------------------- #
def _finish(key: str, samples: int, full_profile: list[float | None], boot_bests: list[int | None]) -> SourceResult:
    scores = offset_scores(full_profile)
    best = _best(scores)
    result = SourceResult(key=key, samples=samples, usable=False, profile=_scaled(full_profile))
    result.contrast = contrast(full_profile)
    if best is None:
        result.reason = "not enough hours of the day covered yet"
        return result
    counts = Counter(b for b in boot_bests if b is not None)
    total = sum(counts.values()) or 1
    result.best = best
    result.distribution = {o: counts.get(o, 0) / total for o in OFFSETS}
    result.agreement = sum(p for o, p in result.distribution.items() if circ_dist(o, best) <= 1)
    result.sufficiency = min(1.0, samples / FULL_SAMPLES[key])
    if samples < MIN_SAMPLES[key]:
        result.reason = f"only {samples} {SOURCE_UNITS[key]} so far"
    elif result.contrast < 0.2:
        result.reason = "activity is spread around the clock (no clear daily rhythm)"
    else:
        result.usable = True
    return result


def estimate_presence(rows: Sequence[PresenceRow], *, rng: random.Random, iterations: int = 200) -> SourceResult:
    days = presence_days(rows)
    usable_days = sorted(d for d, (_a, cov) in days.items() if sum(cov) >= MIN_DAY_COVERAGE)
    usable_days = usable_days[-PRESENCE_DAYS:]
    if not usable_days:
        return SourceResult(key="presence", samples=0, usable=False, reason="no tracking data yet")

    vectors = [days[d] for d in usable_days]

    def aggregate(indices: Iterable[int]) -> list[float | None]:
        act = [0.0] * 24
        cov = [0.0] * 24
        for i in indices:
            a, c = vectors[i]
            for h in range(24):
                act[h] += a[h]
                cov[h] += c[h]
        return _ratio(act, cov)

    n = len(vectors)
    full = aggregate(range(n))
    boot: list[int | None] = []
    if n >= 2:
        for _ in range(iterations):
            sample = [rng.randrange(n) for _ in range(n)]
            boot.append(_best(offset_scores(aggregate(sample))))
    else:
        boot.append(_best(offset_scores(full)))
    return _finish("presence", n, full, boot)


def estimate_points(key: str, timestamps: Sequence[float], *, rng: random.Random, iterations: int = 200) -> SourceResult:
    points = dedupe_bursts(timestamps)[-MAX_POINTS:]
    if not points:
        return SourceResult(key=key, samples=0, usable=False, reason="no data")
    full = _smooth(_hist(points))
    boot: list[int | None] = []
    n = len(points)
    for _ in range(iterations):
        sample = [points[rng.randrange(n)] for _ in range(n)]
        boot.append(_best(offset_scores(_smooth(_hist(sample)))))
    return _finish(key, n, list(full), boot)


# --------------------------------------------------------------------------- #
# Combination
# --------------------------------------------------------------------------- #
def friends_top(counts: dict[str, Any] | None, at_ts: float) -> tuple[str, float, int, list[float]] | None:
    """(country, share, friends with a country, offsets) of the friend list's main country."""
    if not counts:
        return None
    countries = {str(k).upper(): int(v) for k, v in (counts.get("countries") or {}).items() if v}
    total = sum(countries.values())
    if total < FRIENDS_MIN:
        return None
    top, n = max(countries.items(), key=lambda kv: kv[1])
    offsets = geo.country_offsets(top, at_ts)
    # Several-zone countries: narrow down with the friends' states when one clearly dominates.
    regions = {
        k.split("-", 1)[1]: int(v)
        for k, v in (counts.get("regions") or {}).items()
        if str(k).upper().startswith(top + "-") and v
    }
    if len(offsets) > 1 and regions:
        region, rn = max(regions.items(), key=lambda kv: kv[1])
        if rn >= FRIENDS_MIN and rn / n >= 0.5:
            offsets = geo.region_offsets(top, region, at_ts) or offsets
    return top, n / total, total, offsets


def estimate_timezone(
    presence_rows: Sequence[PresenceRow] = (),
    points: Mapping[str, Sequence[float]] | None = None,
    *,
    country: str | None = None,
    region: str | None = None,
    friend_countries: dict[str, Any] | None = None,
    reference_ts: float | None = None,
    iterations: int = 200,
    seed: int = 1337,
) -> TimezoneEstimate:
    rng = random.Random(seed)
    points = points or {}
    sources: list[SourceResult] = []
    if presence_rows:
        sources.append(estimate_presence(presence_rows, rng=rng, iterations=iterations))
    for key in POINT_SOURCES:
        if points.get(key):
            sources.append(estimate_points(key, points[key], rng=rng, iterations=iterations))

    if reference_ts is None:
        candidates = [r.ended_at for r in presence_rows] + [t for ts in points.values() for t in ts]
        reference_ts = max(candidates) if candidates else 0.0

    estimate = TimezoneEstimate(offset=None, confidence="none", sources=sources, reference_ts=reference_ts)
    estimate.country = country.upper() if country else None
    usable = [s for s in sources if s.usable]

    primary = max(
        (s for s in sources if s.best is not None),
        key=lambda s: (s.usable, SOURCE_WEIGHTS[s.key] * s.sufficiency),
        default=None,
    )
    if primary is not None:
        estimate.profile = primary.profile
        estimate.quiet = _window(primary.profile, quiet=True)
        estimate.peak = _window(primary.profile, quiet=False)

    if not usable:
        for s in sources:
            if s.reason:
                estimate.notes.append(f"{s.label}: {s.reason}.")
        if not sources:
            estimate.notes.append("No activity data yet.")
        return estimate

    log_p = {o: 0.0 for o in OFFSETS}
    for s in usable:
        weight = SOURCE_WEIGHTS[s.key] * s.sufficiency
        for o in OFFSETS:
            log_p[o] += weight * math.log(0.01 + 0.99 * s.distribution.get(o, 0.0))
    peak = max(log_p.values())
    unnorm = {o: math.exp(v - peak) for o, v in log_p.items()}
    total = sum(unnorm.values())
    prob = {o: v / total for o, v in unnorm.items()}
    best = max(prob, key=lambda o: (prob[o], -abs(o)))

    estimate.offset = best
    estimate.distribution = prob
    estimate.probability = sum(p for o, p in prob.items() if circ_dist(o, best) <= 1)
    estimate.low, estimate.high = _credible_range(prob, best, mass=0.8)

    # Only sources that carry real weight can veto each other.
    strong = [s for s in usable if SOURCE_WEIGHTS[s.key] * s.sufficiency > 0.5]
    disagreement = any(
        circ_dist(a.best, b.best) > 2  # type: ignore[arg-type]
        for i, a in enumerate(strong)
        for b in strong[i + 1 :]
    )
    best_sufficiency = max(s.sufficiency for s in usable)
    best_contrast = max(s.contrast for s in usable)
    if estimate.probability >= 0.75 and best_sufficiency >= 0.7 and best_contrast >= 0.45 and not disagreement:
        estimate.signal = "strong"
    elif estimate.probability >= 0.5 and best_sufficiency >= 0.3:
        estimate.signal = "moderate"
    else:
        estimate.signal = "weak"

    if disagreement:
        parts = ", ".join(f"{s.label} {geo.format_offset(s.best)}" for s in strong)
        estimate.notes.append(f"Sources disagree ({parts}).")
    for s in sources:
        if not s.usable and s.reason and s.samples:
            estimate.notes.append(f"{s.label} not used: {s.reason}.")

    stat_lo = signed_delta(estimate.low, best)  # type: ignore[arg-type]
    stat_hi = signed_delta(estimate.high, best)  # type: ignore[arg-type]
    lo = min(stat_lo, -1) - SCHEDULE_SLACK
    hi = max(stat_hi, 1) + SCHEDULE_SLACK

    def matches(offsets: Sequence[float]) -> bool:
        return any(lo <= signed_delta(c, best) <= hi for c in offsets)

    if estimate.country:
        zones = geo.region_offsets(estimate.country, region, reference_ts)
        if zones:
            estimate.region = str(region).upper()
        estimate.country_offsets = zones or geo.country_offsets(estimate.country, reference_ts)
        if estimate.country_offsets:
            estimate.country_match = matches(estimate.country_offsets)
    top = friends_top(friend_countries, reference_ts)
    if top is not None:
        estimate.friends_country, estimate.friends_share, estimate.friends_total, estimate.friends_offsets = top
        if estimate.friends_offsets and estimate.friends_share >= FRIENDS_USE_SHARE:
            estimate.friends_match = matches(estimate.friends_offsets)

    # Timing alone cannot tell a night owl from someone a few zones further west, so the
    # timezone confidence needs corroboration to be "high": the profile country, or - when
    # the profile has none that fits - a friends list that is mostly in one country.
    via_friends = bool(estimate.friends_match) and not estimate.country_match
    if estimate.country_match:
        estimate.corroboration = "region" if estimate.region else "country"
    elif via_friends:
        estimate.corroboration = "friends"
    firm = bool(estimate.country_match) or (via_friends and (estimate.friends_share or 0) >= FRIENDS_HIGH_SHARE)
    if estimate.signal == "strong":
        estimate.confidence = "high" if firm else "medium"
    elif estimate.signal == "moderate":
        estimate.confidence = "medium" if estimate.corroboration else "low"
    else:
        estimate.confidence = "low"

    slack = 0 if estimate.confidence == "high" else SCHEDULE_SLACK
    estimate.low = best + min(stat_lo, -1) - slack
    estimate.high = best + max(stat_hi, 1) + slack

    country = geo.country_name(estimate.country)
    place = country
    if estimate.region:
        place = f"{geo.region_name(estimate.country, estimate.region) or estimate.region}, {country}"
    estimate.local_offset = float(best)
    confirmed = estimate.country_offsets if estimate.country_match else estimate.friends_offsets if via_friends else []
    if confirmed:
        nearest = min(confirmed, key=lambda c: circ_dist(c, best))
        estimate.local_offset = nearest
        rel = signed_delta(nearest, best)  # keep the displayed range consistent with the estimate
        estimate.low = min(estimate.low, best + rel)
        estimate.high = max(estimate.high, best + rel)
    if estimate.country_match:
        nearest = estimate.local_offset
        if circ_dist(nearest, best) < 0.01:
            estimate.basis = f"Activity timing agrees with the profile location ({place})."
        else:
            estimate.basis = (
                f"Activity timing ({geo.format_offset(best)}) is consistent with the profile "
                f"location ({place}, {geo.format_offset(nearest)})."
            )
    elif via_friends:
        friends = geo.country_name(estimate.friends_country)
        share = f"{(estimate.friends_share or 0) * 100:.0f}%"
        estimate.basis = f"Activity timing is consistent with where most friends are ({friends}, {share})."
        if estimate.country_match is False:
            estimate.basis += f" The profile country ({place}) does not match."
    elif estimate.country_match is False:
        zone_list = ", ".join(geo.format_offset(c) for c in estimate.country_offsets[:3])
        estimate.basis = f"Activity timing only. Profile location {place} ({zone_list}) does not match."
    else:
        estimate.basis = "Activity timing only; assumes a typical sleep schedule."
    estimate.regions = geo.regions_for_offset(estimate.local_offset, reference_ts)
    return estimate


def _credible_range(prob: dict[int, float], best: int, mass: float) -> tuple[int, int]:
    """Grow a contiguous window around `best` until it holds `mass` of the probability."""
    lo = hi = 0  # offsets relative to best
    acc = prob[best]

    def at(rel: int) -> float:
        return prob[_wrap(best + rel)]

    while acc < mass and hi - lo < 23:
        left, right = at(lo - 1), at(hi + 1)
        if right >= left:
            hi += 1
            acc += right
        else:
            lo -= 1
            acc += left
    return _wrap(best + lo), _wrap(best + hi)


def _wrap(offset: int) -> int:
    """Map any integer hour offset into the candidate range [-11, 12]."""
    return ((offset + 11) % 24) - 11


def _display(offset: float) -> float:
    """Map an unwrapped offset into the real-world range UTC-12 … UTC+14."""
    while offset > 14:
        offset -= 24
    while offset < -12:
        offset += 24
    return offset


def local_hour_profile(estimate: TimezoneEstimate) -> list[float | None]:
    """The display profile rotated into the estimated local time (whole hours)."""
    if not estimate.profile or estimate.local_offset is None:
        return estimate.profile
    shift = int(round(estimate.local_offset))
    return [estimate.profile[(h - shift) % 24] for h in range(24)]

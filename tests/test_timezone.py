import pytest

from steam_tracker.analysis import geo
from steam_tracker.analysis.timezone import (
    TEMPLATE,
    circ_dist,
    dedupe_bursts,
    estimate_timezone,
    local_hour_profile,
    signed_delta,
)
from steam_tracker.database import PresenceRow

from .synthetic import DAY, EPOCH, HOUR, Person, activity_points, presence_rows


@pytest.mark.parametrize("offset", [-8, -5, -3, 0, 1, 3, 5, 8, 9, 10, 12])
def test_recovers_offset_for_typical_schedule(offset):
    est = estimate_timezone(presence_rows(Person(offset), 14, seed=offset + 40), iterations=80)
    assert est.offset is not None
    assert circ_dist(est.offset, offset) <= 1
    assert est.signal == "strong"
    assert est.confidence == "medium"  # no profile country to corroborate
    lo, hi = signed_delta(est.low, est.offset), signed_delta(est.high, est.offset)
    assert lo <= signed_delta(offset, est.offset) <= hi


def test_night_owl_is_covered_by_range_and_fixed_by_country():
    rows = presence_rows(Person(3, sleep_start=4.5), 14, seed=9)
    est = estimate_timezone(rows, iterations=80)
    assert est.offset in (0, 1, 2)  # looks further west, as documented
    lo, hi = signed_delta(est.low, est.offset), signed_delta(est.high, est.offset)
    assert lo <= signed_delta(3, est.offset) <= hi
    corrected = estimate_timezone(rows, country="TR", iterations=80)
    assert corrected.local_offset == 3 and corrected.country_match is True
    assert corrected.label == "UTC+3"
    assert corrected.low <= 3 <= corrected.high  # the shown range always contains the estimate


def test_country_mismatch_is_reported():
    est = estimate_timezone(presence_rows(Person(3), 14, seed=2), country="US", iterations=60)
    assert est.country_match is False
    assert est.local_offset == est.offset
    assert "does not match" in est.basis


def test_too_little_data():
    est = estimate_timezone(presence_rows(Person(1), 1, seed=1)[:10], iterations=20)
    assert est.confidence in ("none", "low")
    empty = estimate_timezone([], {})
    assert empty.offset is None and empty.confidence == "none"


def test_flat_activity_is_not_trusted():
    rows = [
        PresenceRow(i, "x", 1, None, None, "desktop", EPOCH + i * DAY, EPOCH + (i + 1) * DAY, False)
        for i in range(10)
    ]
    est = estimate_timezone(rows, iterations=20)
    assert est.offset is None
    assert any("around the clock" in n for n in est.notes)


def test_points_only_and_bursts():
    pts = activity_points(Person(-5), 300, seed=3)
    est = estimate_timezone([], {"achievements": pts}, iterations=80)
    assert circ_dist(est.offset, -5) <= 1
    burst = [EPOCH + i for i in range(50)]  # 50 unlocks in one minute count once
    assert len(dedupe_bursts(burst)) == 1


def test_tracker_gaps_are_not_inactivity():
    """Only observing evenings (tracker off at night) must not invent a sleep window."""
    rows = [r for r in presence_rows(Person(0), 14, seed=5) if 17 <= (r.started_at % DAY) / HOUR < 23]
    est = estimate_timezone(rows, iterations=20)
    assert est.offset is None
    assert est.sources[0].reason == "not enough hours of the day covered yet"


def test_local_profile_rotation_and_geo():
    est = estimate_timezone(presence_rows(Person(3), 10, seed=4), country="TR", iterations=40)
    local = local_hour_profile(est)
    assert local[3 + 0] == est.profile[0]
    assert geo.format_offset(5.5) == "UTC+5:30"
    assert geo.format_offset(-3) == "UTC-3"
    assert "Türkiye" in geo.regions_for_offset(3, EPOCH)
    assert "Rusya (Moskova)" in geo.regions_for_offset(3, EPOCH, lang="tr")
    assert geo.country_name("DE", "tr") == "Almanya"
    assert len(TEMPLATE) == 24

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


# --------------------------------------------------------------------------- #
# v3.2: friendship times, state/province, friends' countries
# --------------------------------------------------------------------------- #
def test_friendship_times_are_a_weak_extra_source():
    rows = presence_rows(Person(-5), 14, seed=21)
    friends = activity_points(Person(-5), 120, seed=8)
    est = estimate_timezone(rows, {"friends": friends}, iterations=40)
    source = next(s for s in est.sources if s.key == "friends")
    assert source.usable and circ_dist(source.best, -5) <= 1
    assert circ_dist(est.offset, -5) <= 1


def test_region_narrows_a_country_with_several_zones():
    rows = presence_rows(Person(-8), 14, seed=13)
    est = estimate_timezone(rows, country="US", region="WA", iterations=60)
    assert est.region == "WA" and est.country_offsets == [-8.0]  # January: PST
    assert est.country_match is True and est.corroboration == "region"
    assert est.local_offset == -8 and "Washington" in est.basis
    # the whole US spans UTC-5 ... UTC-10, but New York alone does not fit a European day
    european = presence_rows(Person(1), 14, seed=13)
    assert estimate_timezone(european, country="US", region="NY", iterations=60).country_match is False
    assert geo.region_offsets("US", "TX", EPOCH) == [-7.0, -6.0]
    assert geo.region_offsets("US", "ZZ", EPOCH) == [] and geo.region_offsets("TR", "34", EPOCH) == []


def test_friends_countries_corroborate_when_the_profile_has_none():
    rows = presence_rows(Person(-5), 14, seed=31)
    mostly_us = {"countries": {"US": 40, "CA": 4, "GB": 2}, "regions": {"US-NY": 22, "US-FL": 6}}
    est = estimate_timezone(rows, friend_countries=mostly_us, iterations=60)
    assert est.country is None
    assert est.friends_country == "US" and est.friends_total == 46 and est.friends_offsets == [-5.0]
    assert est.friends_match is True and est.corroboration == "friends"
    assert est.confidence == "high"  # 87% of friends in one country
    assert "most friends" in est.basis

    split = {"countries": {"US": 12, "BR": 9}, "regions": {}}  # 57%: enough to corroborate, not for "high"
    est = estimate_timezone(rows, friend_countries=split, iterations=60)
    assert est.corroboration == "friends" and est.confidence == "medium"

    few = {"countries": {"US": 3}}
    est = estimate_timezone(rows, friend_countries=few, iterations=60)
    assert est.friends_country is None and est.corroboration is None


def test_friends_can_stand_in_for_a_wrong_profile_country():
    rows = presence_rows(Person(3), 14, seed=17)
    est = estimate_timezone(rows, country="US", friend_countries={"countries": {"TR": 30, "DE": 3}}, iterations=60)
    assert est.country_match is False and est.friends_match is True
    assert est.corroboration == "friends" and est.local_offset == 3
    assert "does not match" in est.basis


def test_peak_window_is_the_long_evening_not_one_stray_hour():
    # one 90% hour after midnight, but the whole evening sits at ~88%
    from steam_tracker.analysis.timezone import _window

    hourly = [0.64, 0.90, 0.51, 0.29, 0.17, 0.01, 0, 0, 0, 0, 0, 0.07,
              0.32, 0.37, 0.47, 0.44, 0.39, 0.46, 0.88, 0.88, 0.87, 0.75, 0.86, 0.89]
    assert _window(hourly, quiet=False) == (18, 6)  # 18:00-00:00, not 01:00-02:00
    assert _window(hourly, quiet=True) == (4, 8)


def test_quiet_window_prefers_the_longest_quiet_stretch_and_stops_at_unobserved_hours():
    from steam_tracker.analysis.timezone import _window

    hourly: list[float | None] = [1.0] * 24
    hourly[4] = 0.0  # a single quiet hour first ...
    for h in range(16, 24):
        hourly[h] = 0.0  # ... and a long quiet evening later
    assert _window(hourly, quiet=True) == (16, 8)
    hourly[19] = None  # not observed: the stretch cannot run through it
    assert _window(hourly, quiet=True) == (20, 4)

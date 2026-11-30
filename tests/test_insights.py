"""Conclusions drawn from the data, in English and Turkish."""
from __future__ import annotations

import time

import pytest

from steam_tracker.insights import build_insights, dur, number, pct
from steam_tracker.report import build_report

from .demo_data import DEMO_PLAYERS, build_demo

NOW = time.time()


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    path = tmp_path_factory.mktemp("insights") / "demo.db"
    config, db = build_demo(path, NOW, days=21)
    yield config, db
    db.close()


def _insights(demo, name: str, lang: str = "en"):
    config, db = demo
    player = next(p for p in DEMO_PLAYERS if p.name == name)
    report = build_report(player.steamid, config=config, db=db, client=None, now=NOW, days=60)
    return {i.id: i for i in build_insights(report, lang)}


def test_office_worker_pattern(demo):
    found = _insights(demo, "Kestrel")
    assert found["timezone"].text.startswith("Likely timezone UTC+3")
    assert "work_hours" in found and found["work_hours"].chart == "heatmap"
    assert "night_owl" not in found


def test_night_owl_is_flagged_without_shifting_the_timezone(demo):
    found = _insights(demo, "nocturne")
    assert "night_owl" in found
    # plays until ~04:30, but the profile country (TR) keeps the estimate at UTC+3
    assert "UTC+3" in found["timezone"].text


def test_ban_record_is_a_warning(demo):
    found = _insights(demo, "Brickwall")
    assert found["bans"].tone == "warning" and "1 VAC" in found["bans"].text
    assert "UTC-5" in found["timezone"].text


def test_every_insight_names_a_chart_that_exists(demo):
    known = {
        "daily", "rhythm", "hourly", "heatmap", "timezone", "games", "sessions", "clients", "library", "points",
        "strips", "together", "friends", None,
    }
    for p in DEMO_PLAYERS:
        for insight in _insights(demo, p.name).values():
            assert insight.chart in known, (p.name, insight.id, insight.chart)
            assert insight.tone in ("neutral", "notable", "warning")


def test_turkish_output(demo):
    en = _insights(demo, "Kestrel", "en")
    tr = _insights(demo, "Kestrel", "tr")
    assert en.keys() == tr.keys()
    assert tr["timezone"].text.startswith("Muhtemel saat dilimi UTC+3")
    assert "Türkiye" in tr["timezone"].text
    assert "sizin saatinizle" not in tr["peak_quiet"].text  # Kestrel's clock is their own (estimated) time
    assert all(i.text != en[k].text for k, i in tr.items() if k != "names")


def test_formatters():
    assert pct(0.234, "en") == "23%" and pct(0.234, "tr") == "%23"
    assert number(1234.5, "en") == "1,234.5" and number(1234.5, "tr") == "1.234,5"
    assert dur(2 * 3600 + 5 * 60, "en") == "2h 05m"
    assert dur(2 * 3600 + 5 * 60, "tr") == "2 sa 05 dk"
    assert dur(3 * 86400 + 3600, "en") == "3d 1h"


def test_rhythm_windows_follow_the_session_that_started_them():
    from steam_tracker.analysis.activity import HOUR, daily_windows
    from steam_tracker.database import PresenceRow

    day0 = 20_000 * 86400  # a midnight in UTC

    def row(i, state, start_h, end_h):
        return PresenceRow(i, "x", state, None, None, "desktop", day0 + start_h * HOUR, day0 + end_h * HOUR, False)

    rows = [
        row(1, 1, 23, 30.5),  # 23:00 -> 06:30 next morning: past the 05:00 day boundary
        row(2, 0, 30.5, 38),
        row(3, 1, 38, 42),  # 14:00 -> 18:00 on day 2
    ]
    first, second = daily_windows(rows, 0.0)
    assert (first.first, first.last) == (18.0, 24.0)  # 23:00 .. clipped at 05:00
    # day 2 starts with its own session at 14:00, not with the night's tail at 05:00
    assert (second.first, second.last) == (9.0, 13.0)
    assert second.online == 5.5 * HOUR  # 05:00-06:30 still counts as online time that day


def test_first_online_today_knows_when_tracking_saw_it_begin():
    from steam_tracker.analysis.activity import HOUR, first_online
    from steam_tracker.database import PresenceRow

    day0 = 20_000 * 86400  # a midnight in UTC
    now = day0 + 15 * HOUR

    def row(i, state, start_h, end_h):
        return PresenceRow(i, "x", state, None, None, "desktop", day0 + start_h * HOUR, day0 + end_h * HOUR, False)

    # offline overnight, then online at 08:15: seen begin
    rows = [row(1, 0, -3, 8.25), row(2, 1, 8.25, 9), row(3, 0, 9, 12), row(4, 1, 12, 13)]
    assert first_online(rows, day0, now) == (day0 + 8.25 * HOUR, True)
    # a session from 23:30 that ran past midnight: today's online time began yesterday
    rows = [row(1, 0, -5, -0.5), row(2, 1, -0.5, 0.5), row(3, 2, 0.5, 1), row(4, 0, 1, 9), row(5, 1, 9, 10)]
    assert first_online(rows, day0, now) is None
    # ...but one that ended before midnight does not count
    rows = [row(1, 0, -5, -2), row(2, 1, -2, -1), row(3, 0, -1, 9), row(4, 1, 9, 10)]
    assert first_online(rows, day0, now) == (day0 + 9 * HOUR, True)
    # already online when the tracker started at 10:00: they came online then or earlier
    rows = [row(1, 1, 10, 11), row(2, 0, 11, 14)]
    assert first_online(rows, day0, now) == (day0 + 10 * HOUR, False)
    assert first_online([], day0, now) is None

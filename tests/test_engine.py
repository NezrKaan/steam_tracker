from __future__ import annotations

import pytest

from steam_tracker.config import AlertRule, TrackerConfig
from steam_tracker.database import Database
from steam_tracker.engine import Tracker, rule_matches
from steam_tracker.models import FLAG_CLIENT_MOBILE

from .fakes import A, B, FakeClock, FakeSteam, summary


@pytest.fixture()
def env(tmp_path):
    config = TrackerConfig(api_key="x" * 32, target_users=[A, B], poll_interval=30, deep_refresh_minutes=0)
    db = Database(tmp_path / "t.db").connect()
    steam = FakeSteam()
    clock = FakeClock()
    tracker = Tracker(config, db, steam, clock=clock)
    yield config, db, steam, clock, tracker
    db.close()


def kinds(tracker):
    return [e.kind for e in tracker.events]


def run_for(tracker, clock, seconds, step=30):
    """Poll every `step` seconds for `seconds` (like the real loop)."""
    for _ in range(int(seconds // step)):
        clock.advance(step)
        tracker.poll()


def test_status_game_and_presence_intervals(env):
    _config, db, steam, clock, tracker = env
    steam.set(summary(A, state=1), summary(B, name="Bob", state=0))
    assert tracker.poll()
    assert kinds(tracker).count("new") == 2

    clock.advance(30)
    steam.set(summary(A, state=1, game="Counter-Strike 2"))
    tracker.poll()
    run_for(tracker, clock, 600)  # still playing: same intervals extended
    clock.advance(30)
    steam.set(summary(A, state=3))  # stopped, now away
    tracker.poll()

    assert [e.kind for e in tracker.events if e.steamid == A][-3:] == ["play", "stop", "status"]
    sessions = db.sessions(A)
    assert len(sessions) == 1
    assert sessions[0].duration == 630 and sessions[0].start_observed

    rows = db.presence(A)
    assert [(r.state, r.game_name) for r in rows] == [(1, None), (1, "Counter-Strike 2"), (3, None)]
    assert rows[1].duration == 630
    assert rows[0].ended_at == rows[1].started_at  # contiguous, no gaps


def test_gap_is_not_bridged_and_partial_session(env):
    _config, db, steam, clock, tracker = env
    steam.set(summary(A, state=1, game="Dota 2", gameid="570"), summary(B, state=0))
    tracker.poll()  # first sighting: already in game -> start not observed
    clock.advance(30)
    tracker.poll()
    clock.advance(3600)  # tracker was asleep for an hour
    tracker.poll()

    sessions = sorted(db.sessions(A), key=lambda s: s.started_at)
    assert len(sessions) == 2
    assert sessions[0].duration == 30 and not sessions[0].start_observed
    assert sessions[1].ended_at is None and not sessions[1].start_observed
    rows = db.presence(A)
    assert len(rows) == 2 and rows[0].ended_at < rows[1].started_at
    assert "play" not in kinds(tracker) and "stop" not in kinds(tracker)


def test_restart_resumes_open_rows(env, tmp_path):
    config, db, steam, clock, tracker = env
    steam.set(summary(A, state=1, game="Dota 2", gameid="570"), summary(B, state=0))
    tracker.poll()
    clock.advance(30)
    steam.set(summary(A, state=1, game="Rust", gameid="252490"), summary(B, state=0))
    tracker.poll()

    # new process, 60 s later, same database
    clock.advance(60)
    tracker2 = Tracker(config, db, steam, clock=clock)
    tracker2.poll()
    sessions = db.sessions(A)
    open_rows = [s for s in sessions if s.ended_at is None]
    assert len(open_rows) == 1 and open_rows[0].game_name == "Rust" and open_rows[0].start_observed
    assert len(db.presence(A)) == 2  # second interval simply continued


def test_profile_changes_and_private_profiles(env):
    _config, db, steam, clock, tracker = env
    steam.set(summary(A, name="Alice"), summary(B, state=0))
    tracker.poll()
    clock.advance(30)
    steam.set(summary(A, name="Alicia", country="DE"))
    tracker.poll()
    texts = [e.text for e in tracker.events if e.kind == "profile"]
    assert "Name: “Alice” → “Alicia”" in texts
    assert any("Country" in t for t in texts)

    clock.advance(30)
    steam.set(summary(A, name="Alicia", visibility=1, state=0))
    tracker.poll()
    texts = [e.text for e in tracker.events if e.kind == "profile"]
    assert texts[-1] == "Visibility: “Public” → “Private”"
    assert db.open_presence_row(A) is None  # presence is not recorded for private profiles
    view = next(v for v in tracker.views() if v.steamid == A)
    assert not view.public and view.state is None


def test_client_detection_and_today(env):
    _config, db, steam, clock, tracker = env
    steam.set(summary(A, state=1, flags=FLAG_CLIENT_MOBILE), summary(B, state=0))
    tracker.poll()
    clock.advance(120)
    tracker.poll()
    view = next(v for v in tracker.views() if v.steamid == A)
    assert view.client == "mobile"
    assert view.today_online == pytest.approx(120)
    assert db.presence(A)[0].client == "mobile"


def test_api_failure_backoff_and_recovery(env):
    _config, db, steam, clock, tracker = env
    steam.set(summary(A), summary(B, state=0))
    tracker.poll()
    steam.fail_next = 1
    clock.advance(30)
    assert tracker.poll() is False
    assert tracker.status.consecutive_failures == 1
    clock.advance(30)
    assert tracker.poll() is True
    assert tracker.status.consecutive_failures == 0
    assert [e.kind for e in tracker.events][-1] == "info"


def test_missing_profile_reported_once(env):
    _config, _db, steam, clock, tracker = env
    steam.set(summary(A))
    tracker.poll()
    clock.advance(30)
    tracker.poll()
    assert sum(1 for e in tracker.events if e.kind == "error" and e.steamid == B) == 1
    view = next(v for v in tracker.views() if v.steamid == B)
    assert not view.found


def test_alert_rules():
    rule = AlertRule(name="night", match={"event_kind": "game", "game": "counter", "between_hours": [22, 4]})
    assert rule_matches(rule, "game", {"game": "Counter-Strike 2"}, local_hour=23)
    assert rule_matches(rule, "game", {"game": "Counter-Strike 2"}, local_hour=3)
    assert not rule_matches(rule, "game", {"game": "Counter-Strike 2"}, local_hour=12)
    assert not rule_matches(rule, "status", {"game": "Counter-Strike 2"}, local_hour=23)


def test_deep_refresh_events(tmp_path):
    config = TrackerConfig(api_key="x" * 32, target_users=[A], poll_interval=30, deep_refresh_minutes=30)
    db = Database(tmp_path / "d.db").connect()
    steam, clock = FakeSteam(), FakeClock()
    tracker = Tracker(config, db, steam, clock=clock, estimate_iterations=10)
    steam.set(summary(A))
    steam.bans[A] = {"SteamId": A, "VACBanned": False, "NumberOfVACBans": 0, "NumberOfGameBans": 0,
                     "CommunityBanned": False, "EconomyBan": "none", "DaysSinceLastBan": 0}
    steam.badges_data[A] = {"player_level": 10, "player_xp": 1000, "badges": [{}, {}]}
    steam.friends[A] = [{"steamid": B, "friend_since": 1_600_000_000}]
    steam.library[A] = {"game_count": 1, "games": [
        {"appid": 730, "name": "Counter-Strike 2", "playtime_forever": 600, "rtime_last_played": 1_767_000_000,
         "has_community_visible_stats": True}]}
    steam.achievements[(A, 730)] = [{"apiname": "WIN", "achieved": 1, "unlocktime": 1_766_000_000, "name": "Win"}]

    tracker.poll()
    clock.advance(10)
    tracker.background(deadline=clock.now + 100)
    assert db.get_snapshot(A, "library")[0]["count"] == 1
    assert len(db.activity_points(A)) == 2  # one last-played + one achievement

    # 30 minutes later: level up, new friend, more playtime, new achievement
    steam.badges_data[A] = {"player_level": 11, "player_xp": 1100, "badges": [{}, {}]}
    steam.summaries[B] = summary(B, name="Bob")
    steam.friends[A] = [{"steamid": B, "friend_since": 1_600_000_000}, {"steamid": "76561198000000002", "friend_since": 1}]
    steam.library[A]["games"][0].update(playtime_forever=700, rtime_last_played=1_767_600_000)
    steam.achievements[(A, 730)].append({"apiname": "ACE", "achieved": 1, "unlocktime": 1_767_590_000, "name": "Ace"})
    steam.bans[A].update(NumberOfGameBans=1)
    clock.advance(31 * 60)
    tracker.poll()
    tracker.background(deadline=clock.now + 100)
    texts = [(e.kind, e.text) for e in tracker.events]
    assert ("level", "Level 10 → 11") in texts
    assert ("bans", "Game ban recorded (total 1)") in texts
    assert ("playtime", "Steam playtime +1h 40m in Counter-Strike 2") in texts
    assert ("achievements", "Unlocked “Ace” in Counter-Strike 2") in texts
    assert any(k == "friends" and t.startswith("Added friend") for k, t in texts)
    assert db.playtime_log(A)[-1]["minutes"] == 700
    db.close()


def test_failed_processing_rolls_back_and_recovers(env, monkeypatch):
    _config, db, steam, clock, tracker = env
    steam.set(summary(A, state=1), summary(B, state=0))
    tracker.poll()
    clock.advance(30)
    steam.set(summary(A, state=1, game="Rust", gameid="252490"))
    original = db.open_session
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("disk hiccup")
        return original(*args, **kwargs)

    monkeypatch.setattr(db, "open_session", flaky)
    tracker.poll()  # fails for A, B still processed
    assert db.sessions(A) == []
    assert tracker._targets[A].player.game_key is None  # memory restored to the last committed state
    clock.advance(30)
    tracker.poll()  # retried successfully
    sessions = db.sessions(A)
    assert len(sessions) == 1 and sessions[0].start_observed
    assert [e.kind for e in tracker.events if e.steamid == A].count("play") == 1


def test_transient_empty_lists_are_not_reported(tmp_path):
    from steam_tracker.collectors import DeepCollector

    db = Database(tmp_path / "g.db").connect()
    steam = FakeSteam()
    events = []
    collector = DeepCollector(steam, db, emit=lambda e, at: events.append(e))
    friends = [{"steamid": str(76561198000000100 + i), "friend_since": 1} for i in range(20)]
    games = [{"appid": i, "name": f"G{i}", "playtime_forever": 100, "rtime_last_played": 1_700_000_000} for i in range(1, 21)]
    steam.friends[A] = friends
    steam.library[A] = {"game_count": 20, "games": games}
    collector.refresh_friends(A, 1.0)
    collector.refresh_library(A, 1.0)

    steam.friends[A] = []  # glitch: empty list
    steam.library[A] = {"game_count": 3, "games": games[:3]}
    collector.refresh_friends(A, 2.0)
    collector.refresh_library(A, 2.0)
    assert events == []
    assert len(db.get_snapshot(A, "friends")[0]["friends"]) == 20

    steam.friends[A] = friends  # back to normal; one game briefly missing, then back with more playtime
    steam.library[A] = {"game_count": 19, "games": games[:19]}
    collector.refresh_friends(A, 3.0)
    collector.refresh_library(A, 3.0)
    games[19] = dict(games[19], playtime_forever=160)
    steam.library[A] = {"game_count": 20, "games": games}
    collector.refresh_library(A, 4.0)
    assert [e.text for e in events] == ["Steam playtime +1h 00m in G20"]
    db.close()


def test_dashboard_renders_hostile_names(env):
    import io

    from rich.console import Console

    from steam_tracker.ui.dashboard import Dashboard
    from steam_tracker.ui.theme import THEME

    _config, _db, steam, clock, tracker = env
    steam.set(summary(A, "[/] evil [bold]", state=1, game="[PROTOTYPE]"), summary(B, "Bob", state=0))
    tracker.poll()
    clock.advance(30)
    steam.set(summary(A, "[/] evil [bold]", state=3), summary(B, "Bob", state=1))
    tracker.poll()
    for width in (60, 80, 120):
        console = Console(width=width, height=24, theme=THEME, record=True, file=io.StringIO())
        console.print(Dashboard(tracker, console).render())
        text = console.export_text()
        assert "[/] evil [bold]" in text or width < 80
        assert "STEAM TRACKER" in text


# --------------------------------------------------------------------------- #
# v3.2: tracker downtime is unknown time; play while appearing offline
# --------------------------------------------------------------------------- #
def gap_events(db):
    return [e for e in db.events(kinds=["gap"])]


def test_restart_after_downtime_records_a_gap(env):
    config, db, steam, clock, tracker = env
    steam.set(summary(A, state=1), summary(B, state=0))
    tracker.poll()
    clock.advance(30)
    tracker.poll()
    tracker.stop_run()
    stopped_at = clock.now
    assert db.runs() == [(stopped_at - 30, stopped_at)]

    clock.advance(5 * 3600)  # the tracker was off for five hours
    tracker2 = Tracker(config, db, steam, clock=clock)
    tracker2.poll()
    gaps = gap_events(db)
    assert len(gaps) == 1 and gaps[0]["data"] == {"start": stopped_at, "end": clock.now, "reason": "stopped"}
    assert gaps[0]["steamid"] == "" and "counted as unknown" in gaps[0]["summary"]
    # shown in every profile's history, and never written as offline
    assert len(db.events(A, kinds=["gap"])) == 1 and len(db.events(B, kinds=["gap"])) == 1
    rows = db.presence(A)
    assert len(rows) == 2 and rows[0].ended_at == stopped_at and rows[1].started_at == clock.now


def test_short_restart_is_not_a_gap(env):
    config, db, steam, clock, tracker = env
    steam.set(summary(A), summary(B, state=0))
    tracker.poll()
    tracker.stop_run()
    clock.advance(60)
    Tracker(config, db, steam, clock=clock).poll()
    assert gap_events(db) == []


def test_sleeping_computer_and_steam_outage_are_gaps(env):
    _config, db, steam, clock, tracker = env
    steam.set(summary(A), summary(B, state=0))
    tracker.poll()
    clock.advance(2 * 3600)  # laptop lid closed: no polls at all
    tracker.poll()
    assert gap_events(db)[0]["data"]["reason"] == "paused"

    clock.advance(30)
    steam.fail_next = 30
    for _ in range(30):  # Steam down for a quarter of an hour
        clock.advance(30)
        assert tracker.poll() is False
    clock.advance(30)
    assert tracker.poll() is True
    latest = gap_events(db)[0]
    assert latest["data"]["reason"] == "unreachable" and latest["data"]["end"] - latest["data"]["start"] >= 900
    assert [e.kind for e in tracker.events][-1] == "gap"


def test_hidden_play_is_detected_and_counted_today(tmp_path):
    config = TrackerConfig(api_key="x" * 32, target_users=[A], poll_interval=30, deep_refresh_minutes=30)
    db = Database(tmp_path / "h.db").connect()
    steam, clock = FakeSteam(), FakeClock(1_767_600_000.0)  # 2026-01-05 08:00 UTC
    tracker = Tracker(config, db, steam, clock=clock, estimate_iterations=10)
    steam.set(summary(A, state=0))  # appears offline the whole time
    game = {"appid": 252490, "name": "Rust", "playtime_forever": 6000, "rtime_last_played": 1_767_000_000,
            "has_community_visible_stats": False}
    steam.library[A] = {"game_count": 1, "games": [game]}
    tracker.poll()
    clock.advance(10)
    tracker.background(deadline=clock.now + 100)  # first library read: the baseline
    # Watched for 2.5 h without play first: right after a start, unexplained playtime could
    # still come from before tracking began, so it is never called hidden play.
    for step in range(1, 10):
        for _ in range(60):
            clock.advance(30)
            tracker.poll()
        if step > 5:  # then each half hour the playtime grows by 30 minutes
            game["playtime_forever"] += 30
        tracker.background(deadline=clock.now + 100)
    assert len(db.library_checks(A)) == 10
    hidden = [e for e in tracker.events if e.kind == "hidden"]
    assert len(hidden) == 1 and "Rust" in hidden[0].text
    view = tracker.views()[0]
    assert view.hidden_today >= 100 * 60 and view.today_online == view.hidden_today
    assert view.hidden_last["game"] == "Rust"
    # a restart does not announce it again
    Tracker(config, db, steam, clock=clock).poll()
    assert len(db.events(A, kinds=["hidden"])) == 1
    db.close()

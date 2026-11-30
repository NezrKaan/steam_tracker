"""Tracked profiles playing together, and the friends' country counts."""
from __future__ import annotations

from steam_tracker.analysis.together import combine, lobby_spans, partners, same_game_spans
from steam_tracker.collectors import DeepCollector, count_friend_countries
from steam_tracker.config import TrackerConfig
from steam_tracker.database import Database, PresenceRow
from steam_tracker.engine import Tracker

from .fakes import A, B, FakeClock, FakeSteam, summary

H = 3600.0
T0 = 1_767_571_200.0


def game_row(sid, start_h, end_h, game="730", state=1):
    return PresenceRow(0, sid, state, game, "Counter-Strike 2" if game else None, "desktop", T0 + start_h * H, T0 + end_h * H, False)


def sighting(sid, lobby, start_h, end_h, server=None):
    return {"steamid": sid, "lobby": lobby, "server": server, "game_id": "730", "game": "Counter-Strike 2",
            "start": T0 + start_h * H, "end": T0 + end_h * H}


def test_same_lobby_is_confirmed():
    spans = lobby_spans([sighting(A, "L1", 20, 22), sighting(B, "L1", 20.5, 23), sighting(B, "L2", 10, 11)], A, B)
    assert len(spans) == 1 and spans[0].basis == "lobby" and spans[0].confirmed
    assert spans[0].seconds == 1.5 * H


def test_same_game_counts_only_between_friends():
    a = [game_row(A, 20, 22)]
    b = [game_row(B, 21, 23)]
    assert [s.seconds for s in same_game_spans(a, b)] == [H]
    names = {A: "Alice", B: "Bob"}
    rows = {A: a, B: b}
    assert partners(A, {B: names[B]}, rows, [], friends={}) == []  # strangers in the same game
    found = partners(A, {B: names[B]}, rows, [], friends={A: {B}})
    assert found[0].name == "Bob" and found[0].basis == "likely" and found[0].seconds == H


def test_short_overlap_and_other_games_are_ignored():
    assert same_game_spans([game_row(A, 20, 21)], [game_row(B, 20.75, 22)]) == []  # 15 minutes
    assert same_game_spans([game_row(A, 20, 22)], [game_row(B, 20, 22, game="570")]) == []


def test_lobby_sighting_upgrades_a_likely_session():
    spans = combine(same_game_spans([game_row(A, 20, 22)], [game_row(B, 20, 22)])
                    + lobby_spans([sighting(A, "L", 21, 21.5), sighting(B, "L", 21, 21.5)], A, B))
    assert len(spans) == 1 and spans[0].basis == "lobby" and spans[0].seconds == 2 * H


def test_engine_reports_playing_together_once(tmp_path):
    config = TrackerConfig(api_key="x" * 32, target_users=[A, B], poll_interval=30, deep_refresh_minutes=0)
    db = Database(tmp_path / "t.db").connect()
    steam, clock = FakeSteam(), FakeClock()
    tracker = Tracker(config, db, steam, clock=clock)
    lobby = {"lobbysteamid": "109775241500000042"}
    steam.set(summary(A, game="Counter-Strike 2", **lobby), summary(B, name="Bob", game="Counter-Strike 2", **lobby))
    for _ in range(5):
        tracker.poll()
        clock.advance(30)
    events = [e for e in tracker.events if e.kind == "together"]
    assert len(events) == 1 and "Bob" in events[0].text and events[0].data["basis"] == "lobby"
    # stored for both profiles, so each history shows it
    assert len(db.events(A, kinds=["together"])) == 1 and len(db.events(B, kinds=["together"])) == 1
    assert {v.steamid: v.together for v in tracker.views()} == {A: ["Bob"], B: ["Alice"]}
    sightings = db.lobby_sightings([A, B])
    assert len(sightings) == 2 and all(s["end"] - s["start"] == 120 for s in sightings)

    # apart for a while, then together again: a new event
    steam.set(summary(A, game="Counter-Strike 2"), summary(B, name="Bob", state=0))
    for _ in range(25):
        tracker.poll()
        clock.advance(30)
    steam.set(summary(A, game="Counter-Strike 2", **lobby), summary(B, name="Bob", game="Counter-Strike 2", **lobby))
    tracker.poll()
    assert sum(1 for e in tracker.events if e.kind == "together") == 2
    db.close()


def test_friend_countries_are_counts_only(tmp_path):
    db = Database(tmp_path / "f.db").connect()
    steam = FakeSteam()
    friends = [f"7656119800000{i:04d}" for i in range(12)]
    for i, sid in enumerate(friends):
        country, state = ("US", "WA") if i < 8 else ("TR", "34") if i < 10 else (None, None)
        extra = {"locstatecode": state} if state else {}
        steam.set(summary(sid, name=f"F{i}", country=country, **extra))
    steam.friends[A] = [{"steamid": sid, "friend_since": 1_700_000_000 + i} for i, sid in enumerate(friends)]
    collector = DeepCollector(steam, db)
    collector.refresh_friends(A, T0)
    counts = collector.refresh_friend_countries(A, T0)
    assert counts["countries"] == {"US": 8, "TR": 2} and counts["with_country"] == 10 and counts["checked"] == 12
    assert counts["regions"] == {"US-WA": 8}  # only states of several-zone countries
    stored = db.get_snapshot(A, "friend_countries")[0]
    assert not any(sid in str(stored) for sid in friends)  # nothing about individual friends
    # refreshed at most once a day
    calls = steam.calls.count("summaries")
    collector.refresh_friend_countries(A, T0 + 3600)
    assert steam.calls.count("summaries") == calls
    db.close()


def test_count_friend_countries_ignores_missing_countries():
    out = count_friend_countries({"1": {"loccountrycode": "de"}, "2": {}, "3": {"loccountrycode": "DE", "locstatecode": "BY"}})
    assert out == {"checked": 3, "with_country": 2, "countries": {"DE": 2}, "regions": {}}

import pytest
import requests

from steam_tracker.steam_api import (
    InvalidAPIKey,
    RateLimited,
    SteamAPIError,
    SteamClient,
    TargetNotFound,
)

GABE = "76561197960287930"


class Resp:
    def __init__(self, status=200, payload=None, text="", headers=None):
        self.status_code = status
        self._payload = payload
        self.text = text
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class Session:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        pass


def client(*responses, retries=2):
    return SteamClient("k" * 32, session=Session(*responses), max_retries=retries, sleep=lambda s: None)


def test_summaries_and_batching():
    players = [{"steamid": str(i)} for i in range(150)]
    c = client(Resp(payload={"response": {"players": players[:100]}}), Resp(payload={"response": {"players": players[100:]}}))
    result = c.player_summaries([str(i) for i in range(150)])
    assert len(result) == 150
    assert len(c._session.calls) == 2
    assert c.stats.requests == 2 and c.stats.requests_today == 2


def test_forbidden_html_is_invalid_key():
    with pytest.raises(InvalidAPIKey):
        client(Resp(403, None, "<html>Forbidden</html>")).player_summaries([GABE])


def test_private_friend_list_returns_none():
    assert client(Resp(401, None, "<html>Unauthorized</html>")).friend_list(GABE) is None


def test_private_achievements_json_403_is_not_a_bad_key():
    c = client(Resp(403, {"playerstats": {"error": "Profile is not public", "success": False}}))
    assert c.player_achievements(GABE, 730) is None


def test_no_stats_game_returns_none():
    c = client(Resp(400, {"playerstats": {"error": "Requested app has no stats", "success": False}}))
    assert c.player_achievements(GABE, 12345) is None


def test_retries_on_server_errors_and_network_failures():
    c = client(Resp(502), requests.ConnectionError("down"), Resp(payload={"response": {"players": []}}))
    assert c.player_summaries([GABE]) == {}
    assert c.stats.failures == 2


def test_gives_up_after_retries():
    with pytest.raises(SteamAPIError):
        client(Resp(500), Resp(500), Resp(500)).player_summaries([GABE])


def test_rate_limit():
    c = client(Resp(429, headers={"Retry-After": "2"}), Resp(payload={"response": {"players": []}}))
    assert c.player_summaries([GABE]) == {}
    with pytest.raises(RateLimited):
        client(Resp(429), Resp(429), Resp(429)).player_summaries([GABE])


def test_private_library_is_none():
    assert client(Resp(payload={"response": {}})).owned_games(GABE) is None
    lib = client(Resp(payload={"response": {"game_count": 1, "games": [{"appid": 1}]}})).owned_games(GABE)
    assert lib["game_count"] == 1


def test_resolve_target_paths():
    assert client().resolve_target(f"https://steamcommunity.com/profiles/{GABE}") == GABE
    c = client(Resp(payload={"response": {"success": 1, "steamid": GABE}}))
    assert c.resolve_target("https://steamcommunity.com/id/gabelogannewell") == GABE
    # numeric: vanity miss, then friend code lookup confirms the profile exists
    c = client(Resp(payload={"response": {"success": 42}}), Resp(payload={"response": {"players": [{"steamid": GABE}]}}))
    assert c.resolve_target("22202") == GABE
    with pytest.raises(TargetNotFound):
        client(Resp(payload={"response": {"success": 42}})).resolve_target("nobody_here")


def test_missing_key():
    with pytest.raises(InvalidAPIKey):
        SteamClient("")

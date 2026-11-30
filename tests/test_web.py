"""End-to-end tests of the web GUI's HTTP API (real server, demo data, in-memory Steam)."""
from __future__ import annotations

import http.client
import io
import json
import threading
import time
import zipfile

import pytest

from steam_tracker.config import TrackerConfig
from steam_tracker.steam_api import InvalidAPIKey
from steam_tracker.web.server import create_server

from .demo_data import DEMO_PLAYERS
from .web_demo import LOOKUP_ID, prepare

KESTREL = DEMO_PLAYERS[0].steamid
GOOD_KEY = "ABCDEF0123456789ABCDEF0123456789"
BAD_KEY = "0123456789ABCDEF0123456789ABCDEF"


class _Rejecting:
    """A client whose key Steam refuses."""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def close(self):
        pass

    def player_summaries(self, _ids):
        raise InvalidAPIKey("Forbidden", status=403)


class Client:
    def __init__(self, port: int, host_header: str | None = None) -> None:
        self.port = port
        self.host_header = host_header or f"127.0.0.1:{port}"

    def request(self, method: str, path: str, body=None, headers=None, csrf: bool = True):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        hdrs = {"Host": self.host_header}
        if method != "GET" and csrf:
            hdrs["X-Requested-With"] = "steam-tracker"
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
        hdrs.update(headers or {})
        conn.request(method, path, body=data, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        payload = json.loads(raw) if res.getheader("Content-Type", "").startswith("application/json") else raw
        return res.status, payload, res

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body=body, **kw)

    def put(self, path, body=None, **kw):
        return self.request("PUT", path, body=body, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)


def _start(app, *, token: bool | None = None):
    server = create_server(app, "127.0.0.1", 0, token=token)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    return server, thread


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    directory = tmp_path_factory.mktemp("webdemo")
    prepare(directory, now=time.time())
    return directory


@pytest.fixture
def env(demo_dir, tmp_path):
    """Fresh copy of the demo files for each test, served on a random port."""
    from steam_tracker.web.app import WebApp

    from .web_demo import make_fake_steam

    for name in ("config.json", "steam_tracker.db"):
        (tmp_path / name).write_bytes((demo_dir / name).read_bytes())
    config = TrackerConfig.load(tmp_path / "config.json")
    config.database_path = str(tmp_path / "steam_tracker.db")
    config.save(tmp_path / "config.json")
    from steam_tracker.database import Database

    db = Database(tmp_path / "steam_tracker.db").connect()
    steam = make_fake_steam(db, time.time())
    from .web_demo import make_live

    make_live(db, steam, time.time(), write=False)
    db.close()

    def factory(key, **_kw):
        return _Rejecting() if key == BAD_KEY else steam

    app = WebApp(tmp_path / "config.json", client_factory=factory)
    server, thread = _start(app)
    yield Client(server.server_address[1]), app, steam, tmp_path
    server.shutdown()
    server.server_close()
    app.close()


# --------------------------------------------------------------------------- #
# Static files and security
# --------------------------------------------------------------------------- #
def test_index_and_security_headers(env):
    client, *_ = env
    status, body, res = client.get("/")
    assert status == 200
    assert b"Steam Tracker" in body and b"__VERSION__" not in body
    assert res.getheader("X-Frame-Options") == "DENY"
    assert "default-src 'self'" in res.getheader("Content-Security-Policy")
    assert res.getheader("X-Content-Type-Options") == "nosniff"
    for asset in ("/static/app.js", "/static/charts.js", "/static/i18n.js", "/static/app.css", "/static/favicon.svg"):
        assert client.get(asset)[0] == 200, asset


def test_static_path_traversal_is_refused(env):
    client, *_ = env
    assert client.get("/static/../server.py")[0] == 404
    assert client.get("/static/%2e%2e/server.py")[0] == 404
    assert client.get("/nope.txt")[0] == 404


def test_foreign_host_header_is_refused(env):
    client, *_ = env
    evil = Client(client.port, host_header="evil.example:80")
    status, body, _ = evil.get("/api/meta")
    assert status == 403 and body["error"] == "forbidden_host"


def test_state_changes_need_csrf_header_and_same_origin(env):
    client, *_ = env
    status, body, _ = client.post("/api/engine/stop", csrf=False)
    assert status == 403 and body["error"] == "csrf"
    status, body, _ = client.post("/api/engine/stop", headers={"Origin": "http://evil.example"})
    assert status == 403 and body["error"] == "csrf"
    status, _, _ = client.post("/api/engine/stop", headers={"Origin": f"http://127.0.0.1:{client.port}"})
    assert status == 200


def test_json_body_required(env):
    client, *_ = env
    status, body, _ = client.request("POST", "/api/targets", headers={"X-Requested-With": "steam-tracker", "Content-Type": "text/plain"},
                                     body=None, csrf=True)
    assert status == 400  # empty body: nothing to add
    conn = http.client.HTTPConnection("127.0.0.1", client.port, timeout=10)
    conn.request("POST", "/api/targets", body=b"targets=x", headers={"Host": client.host_header, "X-Requested-With": "steam-tracker",
                                                                      "Content-Type": "application/x-www-form-urlencoded"})
    res = conn.getresponse()
    assert res.status == 415
    conn.close()


def test_unknown_endpoint_and_wrong_method(env):
    client, *_ = env
    assert client.get("/api/nothing-here")[1]["error"] == "unknown_endpoint"
    status, body, _ = client.delete("/api/meta")
    assert status == 405 and body["error"] == "method_not_allowed"


def test_token_is_required_when_not_loopback_only(demo_dir, tmp_path):
    from steam_tracker.web.app import WebApp

    for name in ("config.json", "steam_tracker.db"):
        (tmp_path / name).write_bytes((demo_dir / name).read_bytes())
    app = WebApp(tmp_path / "config.json", client_factory=lambda key, **kw: None)
    server, _thread = _start(app, token=True)
    try:
        c = Client(server.server_address[1])
        assert c.get("/api/meta")[0] == 401
        assert c.get("/api/meta", headers={"X-Token": app.token})[0] == 200
        status, _, res = c.get(f"/?token={app.token}")
        cookie = res.getheader("Set-Cookie")
        assert status == 200 and cookie.startswith(f"st_token={app.token}") and "HttpOnly" in cookie
        assert c.get("/api/meta", headers={"Cookie": f"st_token={app.token}"})[0] == 200
        assert c.get("/api/meta", headers={"Cookie": "st_token=wrong"})[0] == 401
    finally:
        server.shutdown()
        server.server_close()
        app.close()


# --------------------------------------------------------------------------- #
# Read endpoints
# --------------------------------------------------------------------------- #
def test_meta_and_state(env):
    client, *_ = env
    status, meta, _ = client.get("/api/meta")
    assert status == 200 and meta["setup_required"] is False and meta["targets"] == len(DEMO_PLAYERS)
    status, state, _ = client.get("/api/state")
    assert status == 200 and len(state["profiles"]) == len(DEMO_PLAYERS)
    assert state["status"]["state"] == "stopped"
    # while tracking is off, the stored data still produces a timezone and a day ribbon
    kestrel = next(p for p in state["profiles"] if p["steamid"] == KESTREL)
    assert kestrel["tz"]["offset"] == 3 and len(kestrel["hourly"]) == 24
    # the feed is preloaded from history and filtered by sequence number
    assert state["events"] and all(e["history"] for e in state["events"])
    last = state["status"]["seq"]
    assert client.get(f"/api/state?after={last}")[1]["events"] == []


def test_profile_report_in_both_languages(env):
    client, *_ = env
    status, en, _ = client.get(f"/api/profile/{KESTREL}?lang=en")
    assert status == 200
    assert en["player"]["name"] == "Kestrel" and en["tracked"] is True
    assert en["timezone"]["offset"] == 3 and en["timezone"]["confidence"] in ("high", "medium")
    for key in ("daily", "rhythm", "hourly", "heatmap", "games", "sessions"):
        assert en["charts"].get(key), key
    assert len(en["charts"]["heatmap"]) == 7 and len(en["charts"]["heatmap"][0]) == 24
    assert {i["id"] for i in en["insights"]} >= {"timezone", "peak_quiet", "typical_day"}
    _, tr, _ = client.get(f"/api/profile/{KESTREL}?lang=tr")
    assert tr["insights"][0]["text"] != en["insights"][0]["text"]
    assert "saat dilimi" in tr["insights"][0]["text"].lower()
    assert client.get("/api/profile/76561190000000000")[0] == 404


def test_profile_shows_hidden_play_gaps_partners_and_friends(env):
    client, *_ = env
    _, data, _ = client.get(f"/api/profile/{KESTREL}?lang=en")
    k, charts = data["kpis"], data["charts"]
    assert k["hidden_total"] >= 3 * 3600 and k["untracked_total"] >= 30 * 3600
    assert data["coverage"]["hidden"] and all(h["game"] == "Rust" for h in data["coverage"]["hidden"])
    assert {g["reason"] for g in data["coverage"]["gaps"]} == {"stopped", "unreachable"}
    # day-by-day strips: hidden play and untracked time are their own kinds, never "offline"
    kinds = {seg[2] for day in charts["strips"] for seg in day["segments"]}
    assert {"hidden", "untracked", "offline", "game"} <= kinds
    assert all(0 <= seg[0] < seg[1] <= 1440 for day in charts["strips"] for seg in day["segments"])
    assert any(d["hidden"] > 0 for d in charts["daily"]) and any(d["untracked"] > 0 for d in charts["daily"])
    assert any(x["gaps"] for x in charts["rhythm"])
    assert charts["together"][0]["name"] == "nocturne" and charts["together"][0]["basis"] == "confirmed"
    assert charts["friend_countries"]["items"][0]["code"] == "TR"
    assert data["timezone"]["friends"]["country"] == "TR" and data["timezone"]["friends"]["match"] is True
    assert {"hidden", "untracked", "together", "friend_countries"} <= {i["id"] for i in data["insights"]}
    # Brickwall shows no country; most of his friends are in the US
    _, brick, _ = client.get("/api/profile/76561198100000003?lang=tr")
    assert brick["timezone"]["corroboration"] == "friends" and brick["timezone"]["label"] == "UTC-5"
    assert "arkadaş" in next(i["text"] for i in brick["insights"] if i["id"] == "timezone")


def test_lookup_untracked_profile(env):
    client, *_ = env
    status, data, _ = client.get("/api/lookup?q=sable&lang=en")
    assert status == 200
    assert data["steamid"] == LOOKUP_ID and data["tracked"] is False
    assert data["timezone"]["offset"] == 9  # Japan, from achievement and last-played times only
    assert "points" in {i["id"] for i in data["insights"]}
    status, body, _ = client.get("/api/lookup?q=no_such_vanity_name")
    assert status == 404 and body["error"] == "not_found"


def test_history_filters(env):
    client, *_ = env
    status, data, _ = client.get(f"/api/history?kinds=play,stop&since=7d&steamid={KESTREL}&limit=50")
    assert status == 200 and data["items"]
    assert {i["kind"] for i in data["items"]} <= {"play", "stop"}
    assert {i["steamid"] for i in data["items"]} == {KESTREL}
    assert len(data["items"]) <= 50
    assert client.get("/api/history?since=yesterday")[0] == 400


def test_compare(env):
    client, *_ = env
    status, data, _ = client.get("/api/compare?days=7")
    assert status == 200 and len(data["rows"]) == len(DEMO_PLAYERS)
    row = next(r for r in data["rows"] if r["steamid"] == KESTREL)
    assert row["online_per_day"] > 0 and len(row["hourly"]) == 24 and row["tz"]["label"] == "UTC+3"
    assert row["hidden_total"] > 0
    # daily activity: active days and usual hours, on their estimated clock
    assert 0 < row["active_days"] <= row["observed_full_days"] <= 7
    assert row["usual"]["theirs"] is True and row["usual"]["offset"] == 3
    assert row["usual"]["first"] * 4 == int(row["usual"]["first"] * 4)  # to the quarter hour
    pair = data["pairs"][0]
    assert {pair["a"], pair["b"]} == {KESTREL, "76561198100000005"} and pair["basis"] == "confirmed"


def test_history_shows_gaps_once_and_together_once(env):
    client, *_ = env
    _, data, _ = client.get("/api/history?kinds=gap,together,hidden&since=30d&limit=200")
    by_kind = {}
    for item in data["items"]:
        by_kind.setdefault(item["kind"], []).append(item)
    assert len(by_kind["gap"]) == 3 and all(i["data"]["reason"] in ("stopped", "unreachable") for i in by_kind["gap"])
    assert len(by_kind["together"]) == 3  # three lobby evenings, each shown once across profiles
    assert by_kind["hidden"][0]["data"]["game"] == "Rust"
    _, mine, _ = client.get(f"/api/history?kinds=gap&steamid={KESTREL}")
    assert len(mine["items"]) == 3  # tracker-wide gaps belong to every profile's history


def test_export_csv_zip_and_json(env):
    client, *_ = env
    status, body, res = client.get(f"/api/export?format=csv&steamid={KESTREL}")
    assert status == 200 and "attachment" in res.getheader("Content-Disposition")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        names = archive.namelist()
        assert "presence.csv" in names
        presence = archive.read("presence.csv").decode()
        assert presence.startswith("id,steamid") and KESTREL in presence
    status, data, _ = client.get("/api/export?format=json")
    assert status == 200 and set(data) >= {"presence", "game_sessions", "events"}


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
def test_settings_never_return_secrets_and_keep_them_when_masked(env):
    client, app, _steam, path = env
    secret = "https://discord.com/api/webhooks/123/very-secret-token"
    status, s, _ = client.get("/api/settings")
    assert status == 200 and s["api_key"]["set"] and "0000" in s["api_key"]["masked"]
    assert "0" * 32 not in json.dumps(s)
    s["notifiers"] = [{"type": "discord", "enabled": True, "webhook_url": secret, "username": "ST"}]
    status, saved, _ = client.put("/api/settings", body={"notifiers": s["notifiers"]})
    assert status == 200
    masked = saved["notifiers"][0]["webhook_url"]
    assert secret not in json.dumps(saved) and masked.endswith(secret[-6:])
    # sending the masked value back keeps the stored secret
    saved["notifiers"][0]["username"] = "Renamed"
    status, again, _ = client.put("/api/settings", body={"notifiers": saved["notifiers"], "poll_interval": 45})
    assert status == 200 and again["poll_interval"] == 45
    stored = json.loads((path / "config.json").read_text())
    assert stored["notifiers"][0]["webhook_url"] == secret and stored["notifiers"][0]["username"] == "Renamed"
    assert app.config.poll_interval == 45


def test_game_details_are_a_display_setting(env):
    client, app, _steam, path = env
    status, meta, _ = client.get("/api/meta")
    assert status == 200 and meta["show_games"] is False  # reports lead with daily activity
    # the report still carries everything; the page decides what to show
    _, report, _ = client.get(f"/api/profile/{KESTREL}?lang=en")
    assert report["charts"].get("games") and any(i["category"] == "games" for i in report["insights"])
    assert report["kpis"]["usual"]["first"] < report["kpis"]["usual"]["last"]
    status, saved, _ = client.put("/api/settings", body={"show_games": True})
    assert status == 200 and saved["show_games"] is True
    assert client.get("/api/meta")[1]["show_games"] is True
    assert json.loads((path / "config.json").read_text())["show_games"] is True
    client.put("/api/settings", body={"show_games": False})
    assert app.config.show_games is False


def test_settings_validation(env):
    client, app, *_ = env
    status, body, _ = client.put("/api/settings", body={"poll_interval": 2})
    assert status == 400 and body["error"] == "invalid_settings"
    status, body, _ = client.put("/api/settings", body={"display_timezone": "Mars/Olympus_Mons"})
    assert status == 400 and body["error"] == "invalid_settings"
    status, body, _ = client.put("/api/settings", body={"notify_events": ["status", "nonsense"]})
    assert status == 400
    assert app.config.poll_interval == 30  # nothing was applied


def test_api_key_flow(env):
    client, app, _steam, path = env
    status, body, _ = client.post("/api/settings/api-key", body={"api_key": "not-a-key"})
    assert status == 400 and body["error"] == "invalid_key_format"
    status, body, _ = client.post("/api/settings/api-key", body={"api_key": BAD_KEY})
    assert status == 400 and body["error"] == "invalid_key"
    status, body, _ = client.post("/api/settings/api-key", body={"api_key": GOOD_KEY})
    assert status == 200 and body["verified"] is True
    assert body["settings"]["api_key"]["masked"].endswith(GOOD_KEY[-4:]) and GOOD_KEY not in json.dumps(body)
    assert json.loads((path / "config.json").read_text())["api_key"] == GOOD_KEY
    status, body, _ = client.delete("/api/settings/api-key")
    assert status == 200 and body["api_key"]["set"] is False
    assert client.get("/api/meta")[1]["setup_required"] is True
    status, body, _ = client.get(f"/api/lookup?q={KESTREL}")
    assert status == 400 and body["error"] == "no_key"


def test_add_and_remove_targets(env):
    client, app, _steam, _path = env
    status, body, _ = client.post("/api/targets", body={"targets": ["sable", KESTREL, "nobody_with_this_name"]})
    assert status == 200
    by_input = {r["input"]: r for r in body["results"]}
    assert by_input["sable"]["status"] == "added" and by_input["sable"]["name"] == "Sable"
    assert by_input[KESTREL]["status"] == "exists"
    assert by_input["nobody_with_this_name"]["status"] == "not_found"
    assert LOOKUP_ID in app.config.target_users
    assert app.engine.running  # autostart picked the new profile up
    status, body, _ = client.delete(f"/api/targets/{LOOKUP_ID}?purge=1")
    assert status == 200 and body["purged"] is True and LOOKUP_ID not in body["targets"]
    status, body, _ = client.delete(f"/api/targets/{KESTREL}?purge=1")
    assert status == 200
    assert app.db.get_profile(KESTREL) is None and app.db.presence(KESTREL) == []


def test_engine_start_stop_and_user_stop_is_respected(env):
    client, app, *_ = env
    status, body, _ = client.post("/api/engine/start")
    assert status == 200 and body["state"] == "running"
    deadline = time.time() + 10
    while time.time() < deadline:
        state = client.get("/api/state")[1]
        if state["status"].get("polls"):
            break
        time.sleep(0.1)
    assert state["status"]["polls"] >= 1
    live = {p["name"]: p for p in state["profiles"]}
    assert live["Kestrel"]["state"] == "ingame" and live["Kestrel"]["since_exact"] is True
    status, body, _ = client.post("/api/engine/stop")
    assert status == 200 and body["state"] == "stopped"
    # a settings change must not silently restart tracking the user stopped
    client.put("/api/settings", body={"poll_interval": 60})
    assert not app.engine.running


def test_hourly_chart_quiet_band_comes_from_the_chart_itself(env):
    # The band used to be the timezone estimate's quiet window, which can come from another
    # source (achievements, friendships) and so landed on hours shown at 100% online.
    client, *_ = env
    _, data, _ = client.get(f"/api/profile/{KESTREL}?lang=en")
    hourly = data["charts"]["hourly"]
    start, length = data["charts"]["hourly_quiet"]
    observed = [v for v in hourly if v is not None]
    limit = min(observed) + 0.2 * (max(observed) - min(observed))
    for k in range(length):
        value = hourly[(start + k) % 24]
        assert value is not None and value <= limit, (start + k) % 24
    text = next(i["text"] for i in data["insights"] if i["id"] == "peak_quiet")
    assert f"{start:02d}:00–{(start + length) % 24:02d}:00" in text  # the band and the text agree

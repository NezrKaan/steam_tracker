from __future__ import annotations

import json
import time

import pytest
from click.testing import CliRunner

from steam_tracker import cli as cli_module
from steam_tracker.cli import cli
from steam_tracker.config import TrackerConfig
from steam_tracker.engine import Tracker

from .demo_data import DEMO_PLAYERS, build_demo
from .fakes import A, B, FakeClock, FakeSteam, summary

KEY = "K" * 32


@pytest.fixture()
def steam(monkeypatch):
    fake = FakeSteam()
    monkeypatch.setattr(cli_module, "SteamClient", lambda *a, **k: fake)
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    monkeypatch.delenv("STEAM_TRACKER_API_KEY", raising=False)
    return fake


@pytest.fixture()
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def invoke(*args, input=None):
    result = CliRunner().invoke(cli, list(args), input=input, catch_exceptions=False)
    return result


def write_config(path, **extra):
    data = {"api_key": KEY, "target_users": [], **extra}
    path.write_text(json.dumps(data))


def test_welcome_and_help(workdir):
    result = invoke("help")
    assert "steam-tracker report <profile>" in result.output
    assert invoke("--version").output.strip().endswith(cli_module.__version__)
    assert "Full analysis of one profile" in invoke("report", "--help").output
    assert "Open the web app" in invoke("--help").output


@pytest.mark.parametrize("args", [(), ("web", "--no-browser", "--port", "0"), ("gui", "--no-tracking")])
def test_no_command_opens_the_web_app(workdir, monkeypatch, args):
    from steam_tracker.web import server as web_server

    calls = []

    def fake_serve(app, server, *, open_browser=True):
        calls.append((app, server, open_browser))
        server.server_close()
        app.close()

    monkeypatch.setattr(web_server, "serve", fake_serve)
    result = invoke(*args)
    assert result.exit_code == 0, result.output
    assert "http://127.0.0.1:" in result.output
    assert "First run" in result.output  # no config yet: the page asks for the API key
    (app, server, open_browser), = calls
    assert app.config_path == (workdir / "config.json").resolve()
    assert server.server_address[0] == "127.0.0.1" and not server.require_token
    assert open_browser is ("--no-browser" not in args)
    assert app.engine.user_stopped is ("--no-tracking" in args)


def test_group_config_option_reaches_subcommands(workdir, monkeypatch):
    other = workdir / "elsewhere.json"
    write_config(other, target_users=[A])
    monkeypatch.delenv("STEAM_TRACKER_CONFIG", raising=False)
    result = invoke("--config", str(other), "list")
    assert result.exit_code == 0, result.output
    assert A in result.output or "1 profile" in result.output


def test_init_validates_key_and_saves(steam, workdir):
    steam.set(summary("76561197960287930", "Rabscuttle"))
    result = invoke("init", input=f"{KEY}\n45\nn\nn\n")
    assert result.exit_code == 0, result.output
    assert "Key works" in result.output
    saved = json.loads((workdir / "config.json").read_text())
    assert saved["api_key"] == KEY and saved["poll_interval"] == 45
    assert invoke("init").exit_code == 1  # refuses to overwrite


def test_add_list_remove(steam, workdir):
    write_config(workdir / "config.json")
    steam.set(summary(A, "Alice"), summary(B, "Bob"))
    steam.vanity["bobby"] = B
    result = invoke("add", f"https://steamcommunity.com/profiles/{A}/", "https://steamcommunity.com/id/bobby", "!!bad!!")
    assert result.exit_code == 0
    assert "Alice" in result.output and "Bob" in result.output and "added" in result.output
    assert json.loads((workdir / "config.json").read_text())["target_users"] == [A, B]
    assert "already tracked" in invoke("add", A).output

    listing = invoke("list").output
    assert "not seen yet" in listing

    result = invoke("remove", B)
    assert "Removed" in result.output
    assert json.loads((workdir / "config.json").read_text())["target_users"] == [A]


def test_missing_config_and_key(steam, workdir):
    result = CliRunner().invoke(cli, ["list"])
    assert result.exit_code == 1 and "steam-tracker init" in result.output
    (workdir / "config.json").write_text(json.dumps({"target_users": [A]}))
    result = CliRunner().invoke(cli, ["run", "--headless"])
    assert result.exit_code == 1 and "No Steam Web API key" in result.output


@pytest.fixture()
def demo(workdir):
    now = time.time()
    config, db = build_demo(workdir / "steam_tracker.db", now)
    db.close()
    write_config(workdir / "config.json", target_users=config.target_users)
    return now


def test_report_offline_on_history(demo, steam):
    result = invoke("report", "Kestrel", "--offline")
    assert result.exit_code == 0, result.output
    out = result.output
    for heading in ("PROFILE", "DAILY ACTIVITY", "DAILY RHYTHM", "TIMEZONE ESTIMATE", "RECENT EVENTS", "NAME HISTORY"):
        assert heading in out
    assert "UTC+3" in out and "Türkiye" in out and "Usually online" in out
    # daily activity comes first; game details only when asked for
    assert "GAME DETAILS" not in out and "In game" not in out and "Library" not in out
    detailed = invoke("report", "Kestrel", "--offline", "--game-details").output
    assert "GAME DETAILS" in detailed and "In game" in detailed and "Library" in detailed


def test_report_json(demo, steam):
    result = invoke("report", DEMO_PLAYERS[1].steamid, "--offline", "--json")
    data = json.loads(result.output)
    assert data["name"] == "mira.exe"
    assert data["timezone"]["estimate"] == "UTC+1"
    assert data["timezone"]["confidence"] in ("high", "medium")
    assert data["activity"]["online_hours"] > 0


def test_report_live_untracked_profile(steam, workdir):
    write_config(workdir / "config.json")
    sid = "76561198000000009"
    steam.set(summary(sid, "Stranger", state=1, game="Dota 2", gameid="570", country="DE"))
    steam.bans[sid] = {"SteamId": sid, "VACBanned": True, "NumberOfVACBans": 1, "NumberOfGameBans": 0,
                       "CommunityBanned": False, "EconomyBan": "none", "DaysSinceLastBan": 12}
    steam.library[sid] = {"game_count": 2, "games": [
        {"appid": 570, "name": "Dota 2", "playtime_forever": 6000, "playtime_2weeks": 300,
         "rtime_last_played": 1_767_000_000, "has_community_visible_stats": True},
        {"appid": 10, "name": "Counter-Strike", "playtime_forever": 0},
    ]}
    steam.achievements[(sid, 570)] = [{"apiname": f"A{i}", "achieved": 1, "unlocktime": 1_766_000_000 + i * 7200,
                                       "name": f"A{i}"} for i in range(40)]
    result = invoke("report", sid, "--game-details")
    assert result.exit_code == 0, result.output
    out = result.output
    assert "Stranger" in out and "not tracked" in out and "live data" in out
    assert "VAC ×1" in out
    assert "2 games" in out
    assert "40 in 1 games checked" in out


def test_history_stats_export_doctor(demo, steam, workdir):
    steam.set(summary("76561197960287930", "Rabscuttle"))
    history = invoke("history", "-n", "5")
    assert history.exit_code == 0 and history.output.count("\n") >= 5
    # game events are left out unless asked for (or show_games is on)
    assert "LEVEL" not in invoke("history", "-n", "400").output
    assert "LEVEL" in invoke("history", "--kind", "level").output
    stats = invoke("stats", "--days", "30")
    assert stats.exit_code == 0 and "Kestrel" in stats.output and "UTC+3" in stats.output
    assert "Usual hours" in stats.output and "Rust" not in stats.output  # no top game by default
    assert "Rust" in invoke("stats", "--days", "30", "--game-details").output

    result = invoke("export", "out")
    assert result.exit_code == 0
    assert (workdir / "out" / "presence.csv").stat().st_size > 1000
    result = invoke("export", "outj", "--format", "json", "--target", DEMO_PLAYERS[0].steamid)
    data = json.loads((workdir / "outj" / "steam_tracker_export.json").read_text())
    assert {r["steamid"] for r in data["presence"]} == {DEMO_PLAYERS[0].steamid}

    doctor = invoke("doctor")
    assert "valid (config file)" in doctor.output and "5 tracked" in doctor.output


def test_run_headless_until_interrupted(steam, workdir, monkeypatch):
    write_config(workdir / "config.json", target_users=[A])
    steam.set(summary(A, "Alice", state=1))
    steam.interrupt_after = 3
    clock = FakeClock(time.time())

    class FastTracker(Tracker):
        def __init__(self, *args, **kwargs):
            kwargs["clock"] = clock
            super().__init__(*args, **kwargs)

        def run(self, stop, sleep=None):
            def fake_sleep(seconds):
                clock.advance(seconds)
                if clock.now - self.status.started_at > 45 and steam.summaries[A]["personastate"] == 1:
                    steam.set(summary(A, "Alice", state=1, game="Rust", gameid="252490"))

            return super().run(stop, sleep=fake_sleep)

    monkeypatch.setattr(cli_module, "Tracker", FastTracker)
    result = invoke("run", "--headless")
    assert result.exit_code == 0, result.output
    assert "TRACK" in result.output and "Now tracking" in result.output
    assert "PLAY" in result.output and "Rust" in result.output
    assert "Stopped after" in result.output


def test_run_dashboard_inline(steam, workdir, monkeypatch):
    write_config(workdir / "config.json", target_users=[A])
    steam.set(summary(A, "Alice", state=1))
    steam.interrupt_after = 2
    clock = FakeClock(time.time())

    class FastTracker(Tracker):
        def __init__(self, *args, **kwargs):
            kwargs["clock"] = clock
            super().__init__(*args, **kwargs)

        def run(self, stop, sleep=None):
            return super().run(stop, sleep=clock.advance)

    monkeypatch.setattr(cli_module, "Tracker", FastTracker)
    result = invoke("run", "--inline")
    assert result.exit_code == 0, result.output
    assert "STEAM TRACKER" in result.output and "Alice" in result.output


def test_config_example_parses():
    data = json.loads(invoke("config-example").output)
    data["api_key"] = KEY
    TrackerConfig.model_validate(data)


def test_init_uses_env_key(steam, workdir, monkeypatch):
    monkeypatch.setenv("STEAM_API_KEY", KEY)
    result = invoke("init", input="30\nn\nn\n")
    assert result.exit_code == 0, result.output
    assert "STEAM_API_KEY" in result.output
    assert "api_key" not in json.loads((workdir / "config.json").read_text())


def test_remove_purge_deletes_history(demo, steam, workdir):
    from steam_tracker.database import Database

    sid = DEMO_PLAYERS[2].steamid
    result = invoke("remove", "Brickwall", "--purge", input="y\n")
    assert result.exit_code == 0, result.output
    assert "History deleted" in result.output
    db = Database(workdir / "steam_tracker.db").connect()
    assert db.presence(sid) == [] and db.get_profile(sid) is None
    assert db.presence(DEMO_PLAYERS[0].steamid)  # others untouched
    db.close()


def test_markup_in_names_is_shown_literally(steam, workdir):
    """Persona and game names are user content: '[/]' or '[bold]' must not be parsed as markup."""
    write_config(workdir / "config.json")
    sid = "76561198000000042"
    steam.set(summary(sid, "[TR] Kes[/]trel [bold]x", state=1, game="[PROTOTYPE]", gameid="10150"))
    steam.library[sid] = {"game_count": 1, "games": [{"appid": 10150, "name": "[PROTOTYPE]", "playtime_forever": 90}]}
    result = invoke("report", sid, "--games", "0")
    assert result.exit_code == 0, result.output
    assert "[TR] Kes[/]trel [bold]x" in result.output
    assert "[PROTOTYPE]" in result.output
    assert "[TR] Kes[/]trel" in invoke("add", sid).output

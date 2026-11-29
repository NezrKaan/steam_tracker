import json

import pytest

from steam_tracker.config import ConfigError, TrackerConfig

V2_CONFIG = {
    "api_key": "A" * 32,
    "target_users": ["76561197987548080", " 76561198423626910 ", "76561197987548080"],
    "poll_interval": 30,
    "notifiers": [{"type": "discord", "enabled": False, "webhook_url": "https://discord.com/api/webhooks/x"}],
    "database_path": "steam_tracker.db",
    "log_level": "INFO",
    "log_file": "tracker.log",
    "log_max_bytes": 10485760,
    "log_backup_count": 5,
    "track_profile_changes": True,
    "alert_rules": [],
}


def test_v2_config_still_loads(tmp_path, monkeypatch):
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(V2_CONFIG))
    config = TrackerConfig.load(path)
    assert config.target_users == ["76561197987548080", "76561198423626910"]
    assert config.deep_refresh_minutes == 30 and config.collect.library
    assert config.db_path == tmp_path / "steam_tracker.db"


def test_env_key_wins_and_is_never_written(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"target_users": []}))
    monkeypatch.setenv("STEAM_API_KEY", "E" * 32)
    config = TrackerConfig.load(path)
    assert config.api_key == "E" * 32 and config.key_from_env
    config.target_users.append("76561197960287930")
    config.save()
    saved = json.loads(path.read_text())
    assert "api_key" not in saved
    assert saved["target_users"] == ["76561197960287930"]


def test_invalid_config_has_clear_error(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{ not json")
    with pytest.raises(ConfigError, match="not valid JSON"):
        TrackerConfig.load(path)
    path.write_text(json.dumps({"poll_interval": 1}))
    with pytest.raises(ConfigError, match="poll_interval"):
        TrackerConfig.load(path)


def test_example_is_valid():
    example = TrackerConfig.example()
    example["api_key"] = "x" * 32
    TrackerConfig.model_validate(example)

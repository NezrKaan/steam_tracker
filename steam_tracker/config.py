"""Configuration (config.json) with validation.

Backwards compatible with v2 config files: unknown keys are ignored and every new
setting has a default. The API key can also come from the STEAM_API_KEY
environment variable, which keeps it out of the config file entirely.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator

API_KEY_ENV_VARS = ("STEAM_API_KEY", "STEAM_TRACKER_API_KEY")
DEFAULT_CONFIG_PATH = Path("config.json")

EVENT_KINDS = (
    "status",
    "game",
    "profile",
    "bans",
    "level",
    "friends",
    "library",
    "achievements",
    "together",
    "hidden",
    "alert",
)


class ConfigError(RuntimeError):
    pass


class DiscordNotifierConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: Literal["discord"] = "discord"
    enabled: bool = True
    webhook_url: str
    username: str = "Steam Tracker"


class TelegramNotifierConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: Literal["telegram"] = "telegram"
    enabled: bool = True
    bot_token: str
    chat_id: str


class GenericWebhookConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: Literal["webhook"] = "webhook"
    enabled: bool = True
    url: str
    headers: dict[str, str] = Field(default_factory=dict)


NotifierConfig = DiscordNotifierConfig | TelegramNotifierConfig | GenericWebhookConfig


class AlertRule(BaseModel):
    """User-defined alert. All keys in `match` must hold for the rule to fire.

    Supported keys: event_kind ("status" | "game"), steamid, personaname,
    game (case-insensitive substring), new_state, old_state,
    between_hours [start, end] (evaluated in the display timezone).
    """

    model_config = ConfigDict(extra="ignore")
    name: str
    match: dict = Field(default_factory=dict)
    enabled: bool = True


class CollectConfig(BaseModel):
    """Which extra public data to collect besides live presence."""

    model_config = ConfigDict(extra="ignore")
    bans: bool = True
    level: bool = True
    friends: bool = True
    library: bool = True
    achievements: bool = True
    achievement_games: int = Field(default=30, ge=0, le=500)
    # Country counts of the friend list (only the totals are stored, never who the friends are).
    friend_countries: bool = True


class TrackerConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    api_key: str | None = None
    target_users: list[str] = Field(default_factory=list)
    poll_interval: int = Field(default=30, ge=10, le=3600)
    deep_refresh_minutes: int = Field(default=30, ge=0, le=1440)
    collect: CollectConfig = Field(default_factory=CollectConfig)
    display_timezone: str = "local"
    notifiers: list[NotifierConfig] = Field(default_factory=list)
    notify_events: list[str] = Field(
        default_factory=lambda: ["status", "game", "profile", "bans", "level", "friends", "together", "hidden", "alert"]
    )
    alert_rules: list[AlertRule] = Field(default_factory=list)
    track_profile_changes: bool = True
    language: Literal["auto", "en", "tr"] = "auto"
    # Reports lead with daily activity. Game details (top games, game sessions, library,
    # achievements, Steam-reported playtime, level) are shown only when this is on.
    show_games: bool = False
    web_host: str = "127.0.0.1"
    web_port: int = Field(default=8765, ge=1, le=65535)
    open_browser: bool = True
    autostart: bool = True
    database_path: str = "steam_tracker.db"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_file: str = "tracker.log"
    log_max_bytes: int = 10 * 1024 * 1024
    log_backup_count: int = 5

    _path: Path | None = PrivateAttr(default=None)
    _key_from_env: bool = PrivateAttr(default=False)

    @field_validator("target_users")
    @classmethod
    def _normalise_targets(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for item in value:
            item = str(item).strip()
            if item and item not in seen:
                seen.append(item)
        return seen

    @field_validator("notify_events")
    @classmethod
    def _check_events(cls, value: list[str]) -> list[str]:
        unknown = [v for v in value if v not in EVENT_KINDS]
        if unknown:
            raise ValueError(f"unknown event kinds {unknown}; choose from {list(EVENT_KINDS)}")
        return value

    # ------------------------------------------------------------------ #
    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def key_from_env(self) -> bool:
        return self._key_from_env

    def resolved_api_key(self) -> str | None:
        return self.api_key or None

    def base_dir(self) -> Path:
        return self._path.parent if self._path else Path.cwd()

    def resolve_path(self, value: str) -> Path:
        """Relative paths in the config are relative to the config file location."""
        path = Path(value).expanduser()
        return path if path.is_absolute() else self.base_dir() / path

    @property
    def db_path(self) -> Path:
        return self.resolve_path(self.database_path)

    @property
    def log_path(self) -> Path:
        return self.resolve_path(self.log_file)

    # ------------------------------------------------------------------ #
    @classmethod
    def load(cls, path: str | Path = DEFAULT_CONFIG_PATH) -> TrackerConfig:
        path = Path(path).expanduser()
        if not path.exists():
            raise FileNotFoundError(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path} is not valid JSON (line {exc.lineno}: {exc.msg})") from exc
        try:
            config = cls.model_validate(data)
        except ValueError as exc:
            raise ConfigError(f"{path} has invalid settings:\n{exc}") from exc
        config._path = path.resolve()
        config._apply_env()
        return config

    def _apply_env(self) -> None:
        for var in API_KEY_ENV_VARS:
            value = os.environ.get(var, "").strip()
            if value:
                self.api_key = value
                self._key_from_env = True
                return

    def save(self, path: str | Path | None = None) -> Path:
        target = Path(path).expanduser() if path else (self._path or DEFAULT_CONFIG_PATH)
        data = self.model_dump(mode="json")
        if self._key_from_env:
            # Never copy a key from the environment into the file.
            previous = _read_json(target)
            data["api_key"] = previous.get("api_key") if previous else None
        if not data.get("api_key"):
            data.pop("api_key", None)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            os.replace(tmp_name, target)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        if os.name == "posix":
            try:
                os.chmod(target, 0o600)  # the file may contain an API key
            except OSError:
                pass
        self._path = target.resolve()
        return target

    @classmethod
    def example(cls) -> dict:
        return {
            "api_key": "YOUR_STEAM_WEB_API_KEY (or set the STEAM_API_KEY environment variable)",
            "target_users": ["76561197960287930"],
            "poll_interval": 30,
            "deep_refresh_minutes": 30,
            "collect": {
                "bans": True,
                "level": True,
                "friends": True,
                "library": True,
                "achievements": True,
                "achievement_games": 30,
                "friend_countries": True,
            },
            "display_timezone": "local",
            "notifiers": [
                {
                    "type": "discord",
                    "enabled": False,
                    "webhook_url": "https://discord.com/api/webhooks/...",
                    "username": "Steam Tracker",
                },
                {"type": "telegram", "enabled": False, "bot_token": "123456:ABC...", "chat_id": "@channel"},
            ],
            "notify_events": ["status", "game", "profile", "bans", "level", "friends", "together", "hidden", "alert"],
            "alert_rules": [
                {"name": "Late-night gaming", "match": {"event_kind": "game", "between_hours": [1, 6]}}
            ],
            "track_profile_changes": True,
            "language": "auto",
            "web_host": "127.0.0.1",
            "web_port": 8765,
            "open_browser": True,
            "autostart": True,
            "database_path": "steam_tracker.db",
            "log_level": "INFO",
            "log_file": "tracker.log",
        }


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

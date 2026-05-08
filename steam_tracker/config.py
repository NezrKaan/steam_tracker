"""Configuration management with Pydantic validation."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class DiscordNotifierConfig(BaseModel):
    type: Literal["discord"] = "discord"
    enabled: bool = True
    webhook_url: str
    username: str = "Steam Tracker"


class TelegramNotifierConfig(BaseModel):
    type: Literal["telegram"] = "telegram"
    enabled: bool = True
    bot_token: str
    chat_id: str


class GenericWebhookConfig(BaseModel):
    type: Literal["webhook"] = "webhook"
    enabled: bool = True
    url: str
    headers: dict[str, str] = Field(default_factory=dict)


NotifierConfig = DiscordNotifierConfig | TelegramNotifierConfig | GenericWebhookConfig


class AlertRule(BaseModel):
    """A user-defined alert rule.

    Examples:
      - {"name": "X plays Y", "match": {"steamid": "765...", "game": "Counter-Strike 2"}}
      - {"name": "Anyone goes online overnight", "match": {"new_state": 1, "between_hours": [0, 6]}}
    """
    name: str
    match: dict = Field(default_factory=dict)
    enabled: bool = True


class TrackerConfig(BaseModel):
    api_key: str = Field(..., min_length=10)
    target_users: list[str] = Field(default_factory=list)
    poll_interval: int = Field(default=30, ge=10, le=3600)
    notifiers: list[NotifierConfig] = Field(default_factory=list)
    database_path: str = "steam_tracker.db"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_file: str = "tracker.log"
    log_max_bytes: int = 10 * 1024 * 1024
    log_backup_count: int = 5
    track_profile_changes: bool = True
    alert_rules: list[AlertRule] = Field(default_factory=list)

    @field_validator("target_users")
    @classmethod
    def _normalise_targets(cls, value: list[str]) -> list[str]:
        return [v.strip() for v in value if v.strip()]

    @classmethod
    def load(cls, path: str | Path = "config.json") -> TrackerConfig:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(
                f"Config file not found: {path}. Run `python -m steam_tracker init` first."
            )
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return cls.model_validate(data)

    def save(self, path: str | Path = "config.json") -> None:
        path = Path(path)
        with path.open("w", encoding="utf-8") as f:
            json.dump(self.model_dump(), f, indent=2, ensure_ascii=False)

    @classmethod
    def example(cls) -> dict:
        return {
            "api_key": "YOUR_STEAM_WEB_API_KEY",
            "target_users": [
                "76561198000000000",
            ],
            "poll_interval": 30,
            "notifiers": [
                {
                    "type": "discord",
                    "enabled": False,
                    "webhook_url": "https://discord.com/api/webhooks/...",
                    "username": "Steam Tracker",
                },
                {
                    "type": "telegram",
                    "enabled": False,
                    "bot_token": "123456:ABC-DEF...",
                    "chat_id": "@yourchannel",
                },
            ],
            "database_path": "steam_tracker.db",
            "log_level": "INFO",
            "log_file": "tracker.log",
            "track_profile_changes": True,
            "alert_rules": [],
        }

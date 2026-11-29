"""Notification channels: Discord webhook, Telegram bot, generic JSON webhook.

Sending happens on a small background thread pool so a slow webhook never delays
polling. Failures are logged and otherwise ignored.
"""
from __future__ import annotations

import html
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import requests

from . import __version__
from .config import (
    DiscordNotifierConfig,
    GenericWebhookConfig,
    NotifierConfig,
    TelegramNotifierConfig,
)

logger = logging.getLogger(__name__)
TIMEOUT = 10


@dataclass
class Notification:
    title: str
    description: str
    subject: str | None = None  # player name, rendered bold where supported
    color: int = 0x66C0F4
    thumbnail_url: str | None = None
    fields: list[tuple[str, str]] = field(default_factory=list)
    url: str | None = None


class Notifier:
    name = "notifier"

    def send(self, session: requests.Session, n: Notification) -> int:  # pragma: no cover
        """Send and return the HTTP status code."""
        raise NotImplementedError


class DiscordNotifier(Notifier):
    name = "discord"

    def __init__(self, config: DiscordNotifierConfig) -> None:
        self.config = config

    def send(self, session: requests.Session, n: Notification) -> int:
        description = f"**{_discord_escape(n.subject)}** · {n.description}" if n.subject else n.description
        embed: dict[str, Any] = {
            "title": n.title[:256],
            "description": description[:4000],
            "color": n.color,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "footer": {"text": f"Steam Tracker {__version__}"},
        }
        if n.thumbnail_url:
            embed["thumbnail"] = {"url": n.thumbnail_url}
        if n.fields:
            embed["fields"] = [
                {"name": k[:256], "value": (v or "-")[:1024], "inline": True} for k, v in n.fields[:25]
            ]
        if n.url:
            embed["url"] = n.url
        resp = session.post(
            self.config.webhook_url,
            json={"username": self.config.username, "embeds": [embed]},
            timeout=TIMEOUT,
        )
        if resp.status_code >= 400:
            logger.warning("Discord webhook HTTP %s: %s", resp.status_code, resp.text[:200])
        return resp.status_code


class TelegramNotifier(Notifier):
    name = "telegram"

    def __init__(self, config: TelegramNotifierConfig) -> None:
        self.config = config

    def send(self, session: requests.Session, n: Notification) -> int:
        body = html.escape(n.description)
        if n.subject:
            body = f"<b>{html.escape(n.subject)}</b> · {body}"
        lines = [f"<b>{html.escape(n.title)}</b>", body]
        for key, value in n.fields:
            lines.append(f"<i>{html.escape(key)}:</i> {html.escape(value or '-')}")
        if n.url:
            lines.append(html.escape(n.url))
        resp = session.post(
            f"https://api.telegram.org/bot{self.config.bot_token}/sendMessage",
            json={
                "chat_id": self.config.chat_id,
                "text": "\n".join(lines)[:4000],
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=TIMEOUT,
        )
        if resp.status_code >= 400:
            logger.warning("Telegram HTTP %s: %s", resp.status_code, resp.text[:200])
        return resp.status_code


class GenericWebhookNotifier(Notifier):
    name = "webhook"

    def __init__(self, config: GenericWebhookConfig) -> None:
        self.config = config

    def send(self, session: requests.Session, n: Notification) -> int:
        payload = {
            "title": n.title,
            "subject": n.subject,
            "description": n.description,
            "color": f"#{n.color:06x}",
            "thumbnail": n.thumbnail_url,
            "fields": [{"name": k, "value": v} for k, v in n.fields],
            "url": n.url,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        resp = session.post(self.config.url, json=payload, headers=self.config.headers, timeout=TIMEOUT)
        if resp.status_code >= 400:
            logger.warning("Webhook HTTP %s: %s", resp.status_code, resp.text[:200])
        return resp.status_code


def _discord_escape(text: str) -> str:
    return "".join(f"\\{c}" if c in "*_~`|>" else c for c in text)


def build_notifier(config: NotifierConfig) -> Notifier:
    if isinstance(config, DiscordNotifierConfig):
        return DiscordNotifier(config)
    if isinstance(config, TelegramNotifierConfig):
        return TelegramNotifier(config)
    if isinstance(config, GenericWebhookConfig):
        return GenericWebhookNotifier(config)
    raise ValueError(f"Unknown notifier type: {type(config).__name__}")


class NotificationManager:
    """Fan a notification out to every enabled channel without blocking the caller."""

    def __init__(self, configs: list[NotifierConfig]) -> None:
        self._notifiers = [build_notifier(c) for c in configs if c.enabled]
        self._session = requests.Session()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notify") if self._notifiers else None

    @property
    def enabled(self) -> bool:
        return bool(self._notifiers)

    @property
    def channels(self) -> list[str]:
        return [n.name for n in self._notifiers]

    def dispatch(self, notification: Notification) -> None:
        if not self._pool:
            return
        for notifier in self._notifiers:
            self._pool.submit(self._safe_send, notifier, notification)

    def _safe_send(self, notifier: Notifier, notification: Notification) -> None:
        try:
            notifier.send(self._session, notification)
        except Exception as exc:  # noqa: BLE001 - never let a channel break tracking
            logger.warning("%s notification failed: %s", notifier.name, exc)

    def close(self) -> None:
        if self._pool:
            self._pool.shutdown(wait=True, cancel_futures=False)
        self._session.close()

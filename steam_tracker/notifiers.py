"""Notification dispatchers -- Discord, Telegram, generic webhook."""
from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

import aiohttp

from .config import (
    DiscordNotifierConfig,
    GenericWebhookConfig,
    NotifierConfig,
    TelegramNotifierConfig,
)

logger = logging.getLogger(__name__)


class Notification:
    """Channel-agnostic notification payload."""

    def __init__(
        self,
        title: str,
        description: str,
        color: int = 0x3498DB,
        thumbnail_url: str | None = None,
        fields: list[dict[str, str]] | None = None,
        url: str | None = None,
    ) -> None:
        self.title = title
        self.description = description
        self.color = color
        self.thumbnail_url = thumbnail_url
        self.fields = fields or []
        self.url = url

    def as_plain_text(self) -> str:
        lines = [f"*{self.title}*", self.description]
        for f in self.fields:
            lines.append(f"\n{f['name']}: {f['value']}")
        if self.url:
            lines.append(f"\n{self.url}")
        return "\n".join(lines)


class Notifier(ABC):
    @abstractmethod
    async def send(self, session: aiohttp.ClientSession, notification: Notification) -> None: ...


class DiscordNotifier(Notifier):
    def __init__(self, config: DiscordNotifierConfig) -> None:
        self.config = config

    async def send(self, session: aiohttp.ClientSession, notification: Notification) -> None:
        embed = {
            "title": notification.title,
            "description": notification.description,
            "color": notification.color,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "footer": {"text": "Steam Tracker v2"},
        }
        if notification.thumbnail_url:
            embed["thumbnail"] = {"url": notification.thumbnail_url}
        if notification.fields:
            embed["fields"] = [
                {"name": f["name"], "value": f["value"], "inline": True}
                for f in notification.fields
            ]
        if notification.url:
            embed["url"] = notification.url

        payload = {"username": self.config.username, "embeds": [embed]}
        try:
            async with session.post(
                self.config.webhook_url, json=payload, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status >= 400:
                    body = await resp.text()
                    logger.warning("Discord webhook %s: %s", resp.status, body[:200])
        except Exception as exc:
            logger.warning("Discord notify failed: %s", exc)


class TelegramNotifier(Notifier):
    def __init__(self, config: TelegramNotifierConfig) -> None:
        self.config = config

    async def send(self, session: aiohttp.ClientSession, notification: Notification) -> None:
        url = f"https://api.telegram.org/bot{self.config.bot_token}/sendMessage"
        text_lines = [f"*{_escape_md(notification.title)}*", "", _escape_md(notification.description)]
        if notification.fields:
            text_lines.append("")
            for f in notification.fields:
                text_lines.append(f"_{_escape_md(f['name'])}:_ {_escape_md(f['value'])}")
        if notification.url:
            text_lines.append("")
            text_lines.append(notification.url)
        payload = {
            "chat_id": self.config.chat_id,
            "text": "\n".join(text_lines),
            "parse_mode": "MarkdownV2",
            "disable_web_page_preview": True,
        }
        try:
            async with session.post(
                url, json=payload, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status >= 400:
                    body = await resp.text()
                    logger.warning("Telegram %s: %s", resp.status, body[:200])
        except Exception as exc:
            logger.warning("Telegram notify failed: %s", exc)


class GenericWebhookNotifier(Notifier):
    def __init__(self, config: GenericWebhookConfig) -> None:
        self.config = config

    async def send(self, session: aiohttp.ClientSession, notification: Notification) -> None:
        payload = {
            "title": notification.title,
            "description": notification.description,
            "color": f"#{notification.color:06x}",
            "thumbnail": notification.thumbnail_url,
            "fields": notification.fields,
            "url": notification.url,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        try:
            async with session.post(
                self.config.url,
                json=payload,
                headers=self.config.headers,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status >= 400:
                    body = await resp.text()
                    logger.warning("Webhook %s: %s", resp.status, body[:200])
        except Exception as exc:
            logger.warning("Webhook notify failed: %s", exc)


_TG_ESCAPE_CHARS = r"_*[]()~`>#+-=|{}.!\\"


def _escape_md(text: Any) -> str:
    s = str(text)
    return "".join(f"\\{c}" if c in _TG_ESCAPE_CHARS else c for c in s)


def build_notifier(config: NotifierConfig) -> Notifier:
    if isinstance(config, DiscordNotifierConfig):
        return DiscordNotifier(config)
    if isinstance(config, TelegramNotifierConfig):
        return TelegramNotifier(config)
    if isinstance(config, GenericWebhookConfig):
        return GenericWebhookNotifier(config)
    raise ValueError(f"Unknown notifier type: {type(config).__name__}")


class NotificationManager:
    """Fan-out a notification to all enabled notifiers concurrently."""

    def __init__(self, configs: list[NotifierConfig]) -> None:
        self._notifiers = [build_notifier(c) for c in configs if c.enabled]
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> "NotificationManager":
        self._session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._session is not None:
            await self._session.close()

    async def dispatch(self, notification: Notification) -> None:
        if not self._notifiers or self._session is None:
            return
        await asyncio.gather(
            *(n.send(self._session, notification) for n in self._notifiers),
            return_exceptions=True,
        )

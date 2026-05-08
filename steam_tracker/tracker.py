"""Main tracker engine -- orchestrates polling, change detection, persistence, and notifications."""
from __future__ import annotations

import asyncio
import logging
import logging.handlers
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable

from .config import AlertRule, TrackerConfig
from .database import Database
from .models import (
    GameSession,
    PersonaState,
    ProfileChangeEvent,
    SteamProfile,
    StatusEvent,
)
from .notifiers import Notification, NotificationManager
from .steam_api import SteamClient

logger = logging.getLogger(__name__)


PROFILE_FIELD_LABELS = {
    "personaname": "Display name",
    "realname": "Real name",
    "avatarfull": "Avatar",
    "profileurl": "Profile URL",
    "loccountrycode": "Country",
    "locstatecode": "State",
    "primaryclanid": "Primary clan",
    "communityvisibilitystate": "Visibility",
}


def setup_logging(config: TrackerConfig) -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, config.log_level))
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    root.handlers.clear()
    file_handler = logging.handlers.RotatingFileHandler(
        config.log_file,
        maxBytes=config.log_max_bytes,
        backupCount=config.log_backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


class TrackerEngine:
    """Polls Steam, detects deltas, persists, and emits notifications."""

    EventCallback = Callable[[dict], Awaitable[None]]

    def __init__(self, config: TrackerConfig, *, on_event: EventCallback | None = None) -> None:
        self.config = config
        self._stop_event = asyncio.Event()
        self._on_event = on_event

    def request_stop(self) -> None:
        self._stop_event.set()

    async def _emit(self, event: dict) -> None:
        if self._on_event is not None:
            try:
                await self._on_event(event)
            except Exception:
                logger.exception("on_event callback raised")

    async def run(self) -> None:
        if not self.config.target_users:
            raise RuntimeError("No target_users configured. Add some via the CLI first.")

        db = Database(self.config.database_path)
        await db.connect()

        try:
            async with SteamClient(self.config.api_key) as steam, NotificationManager(
                self.config.notifiers
            ) as notifier:
                logger.info(
                    "Engine started. %d targets, %ds interval.",
                    len(self.config.target_users),
                    self.config.poll_interval,
                )
                await self._emit(
                    {
                        "type": "engine_started",
                        "targets": len(self.config.target_users),
                        "interval": self.config.poll_interval,
                    }
                )

                while not self._stop_event.is_set():
                    cycle_start = datetime.now(timezone.utc)
                    try:
                        players = await steam.get_player_summaries(self.config.target_users)
                        await db.log_fetch(
                            len(self.config.target_users), len(players), error=None
                        )
                    except Exception as exc:
                        logger.exception("Fetch cycle failed")
                        await db.log_fetch(
                            len(self.config.target_users), 0, error=str(exc)
                        )
                        players = []

                    for player_data in players:
                        try:
                            await self._process_player(db, notifier, player_data, cycle_start)
                        except Exception:
                            logger.exception(
                                "Failed to process player %s", player_data.get("steamid")
                            )

                    elapsed = (datetime.now(timezone.utc) - cycle_start).total_seconds()
                    sleep_for = max(0.0, self.config.poll_interval - elapsed)
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=sleep_for)
                    except asyncio.TimeoutError:
                        pass
        finally:
            await db.close()
            logger.info("Engine shutdown complete.")
            await self._emit({"type": "engine_stopped"})

    async def _process_player(
        self,
        db: Database,
        notifier: NotificationManager,
        data: dict,
        now: datetime,
    ) -> None:
        new_profile = SteamProfile.from_api(data)
        old_profile = await db.get_profile(new_profile.steamid)

        if old_profile is None:
            await db.upsert_profile(new_profile)
            if new_profile.gameextrainfo:
                await db.open_session(
                    GameSession(
                        steamid=new_profile.steamid,
                        game_name=new_profile.gameextrainfo,
                        game_id=new_profile.gameid,
                        started_at=now,
                    )
                )
            logger.info(
                "Initialised %s (%s) -- state=%s%s",
                new_profile.personaname,
                new_profile.steamid,
                PersonaState(new_profile.personastate).label,
                f", playing {new_profile.gameextrainfo}" if new_profile.gameextrainfo else "",
            )
            await self._emit(
                {
                    "type": "initialised",
                    "steamid": new_profile.steamid,
                    "profile": new_profile,
                }
            )
            return

        await self._detect_status_change(db, notifier, old_profile, new_profile, now)
        await self._detect_game_change(db, notifier, old_profile, new_profile, now)
        if self.config.track_profile_changes:
            await self._detect_profile_changes(db, notifier, old_profile, new_profile, now)

        await db.upsert_profile(new_profile)

    async def _detect_status_change(
        self,
        db: Database,
        notifier: NotificationManager,
        old: SteamProfile,
        new: SteamProfile,
        now: datetime,
    ) -> None:
        if old.personastate == new.personastate:
            return

        old_state = PersonaState(old.personastate)
        new_state = PersonaState(new.personastate)
        await db.insert_status_event(
            StatusEvent(
                steamid=new.steamid,
                old_state=old.personastate,
                new_state=new.personastate,
                occurred_at=now,
            )
        )
        logger.info(
            "Status %s: %s -> %s",
            new.personaname,
            old_state.label,
            new_state.label,
        )
        await notifier.dispatch(
            Notification(
                title="Status changed",
                description=f"**{new.personaname}** is now **{new_state.label}**",
                color=new_state.color_hex,
                thumbnail_url=new.avatarfull or None,
                fields=[{"name": "From", "value": old_state.label}],
                url=new.profileurl or None,
            )
        )
        await self._emit(
            {
                "type": "status_change",
                "steamid": new.steamid,
                "personaname": new.personaname,
                "old_state": old_state.label,
                "new_state": new_state.label,
            }
        )
        await self._evaluate_alerts(
            notifier,
            event_kind="status",
            payload={
                "steamid": new.steamid,
                "personaname": new.personaname,
                "old_state": old.personastate,
                "new_state": new.personastate,
                "now": now,
            },
        )

    async def _detect_game_change(
        self,
        db: Database,
        notifier: NotificationManager,
        old: SteamProfile,
        new: SteamProfile,
        now: datetime,
    ) -> None:
        old_game = old.gameextrainfo
        new_game = new.gameextrainfo

        if old_game == new_game:
            return

        if old_game:
            closed = await db.close_session(new.steamid, ended_at=now)
            if closed:
                duration_human = _format_duration(closed.duration_seconds or 0)
                logger.info(
                    "%s stopped %s after %s",
                    new.personaname,
                    closed.game_name,
                    duration_human,
                )
                await notifier.dispatch(
                    Notification(
                        title="Stopped playing",
                        description=f"**{new.personaname}** stopped **{closed.game_name}**",
                        color=0xE74C3C,
                        thumbnail_url=new.avatarfull or None,
                        fields=[{"name": "Duration", "value": duration_human}],
                        url=new.profileurl or None,
                    )
                )
                await self._emit(
                    {
                        "type": "game_stopped",
                        "steamid": new.steamid,
                        "personaname": new.personaname,
                        "game": closed.game_name,
                        "duration_seconds": closed.duration_seconds,
                    }
                )

        if new_game:
            await db.open_session(
                GameSession(
                    steamid=new.steamid,
                    game_name=new_game,
                    game_id=new.gameid,
                    started_at=now,
                )
            )
            logger.info("%s started %s", new.personaname, new_game)
            await notifier.dispatch(
                Notification(
                    title="Started playing",
                    description=f"**{new.personaname}** is now playing **{new_game}**",
                    color=0x2ECC71,
                    thumbnail_url=new.avatarfull or None,
                    url=new.profileurl or None,
                )
            )
            await self._emit(
                {
                    "type": "game_started",
                    "steamid": new.steamid,
                    "personaname": new.personaname,
                    "game": new_game,
                }
            )
            await self._evaluate_alerts(
                notifier,
                event_kind="game",
                payload={
                    "steamid": new.steamid,
                    "personaname": new.personaname,
                    "game": new_game,
                    "now": now,
                },
            )

    async def _detect_profile_changes(
        self,
        db: Database,
        notifier: NotificationManager,
        old: SteamProfile,
        new: SteamProfile,
        now: datetime,
    ) -> None:
        diffs = new.diff_profile_fields(old)
        if not diffs:
            return

        events = [
            ProfileChangeEvent(
                steamid=new.steamid,
                field_name=field_name,
                old_value=str(old_val) if old_val is not None else None,
                new_value=str(new_val) if new_val is not None else None,
                occurred_at=now,
            )
            for field_name, (old_val, new_val) in diffs.items()
        ]
        await db.insert_profile_changes(events)

        for field_name, (old_val, new_val) in diffs.items():
            label = PROFILE_FIELD_LABELS.get(field_name, field_name)
            logger.info(
                "Profile change %s: %s %r -> %r",
                new.personaname,
                label,
                old_val,
                new_val,
            )
            await self._emit(
                {
                    "type": "profile_change",
                    "steamid": new.steamid,
                    "personaname": new.personaname,
                    "field": label,
                    "old": str(old_val) if old_val is not None else None,
                    "new": str(new_val) if new_val is not None else None,
                }
            )

        fields_payload = [
            {
                "name": PROFILE_FIELD_LABELS.get(name, name),
                "value": f"`{old_val}` -> `{new_val}`",
            }
            for name, (old_val, new_val) in diffs.items()
        ]
        await notifier.dispatch(
            Notification(
                title="Profile change detected",
                description=f"**{new.personaname}** modified their profile",
                color=0x3498DB,
                thumbnail_url=new.avatarfull or None,
                fields=fields_payload,
                url=new.profileurl or None,
            )
        )

    async def _evaluate_alerts(
        self, notifier: NotificationManager, *, event_kind: str, payload: dict
    ) -> None:
        for rule in self.config.alert_rules:
            if not rule.enabled:
                continue
            if not _rule_matches(rule, event_kind, payload):
                continue
            description = (
                f"Rule **{rule.name}** matched on event `{event_kind}`"
                f" for **{payload.get('personaname', payload.get('steamid'))}**."
            )
            await notifier.dispatch(
                Notification(
                    title="Alert rule fired",
                    description=description,
                    color=0xF1C40F,
                )
            )


def _rule_matches(rule: AlertRule, event_kind: str, payload: dict) -> bool:
    """Lightweight rule evaluator. Supported keys in `match`:
        steamid, personaname, game (substring), new_state, old_state, between_hours [start, end]
    """
    m = rule.match
    if "event_kind" in m and m["event_kind"] != event_kind:
        return False
    if "steamid" in m and str(m["steamid"]) != payload.get("steamid"):
        return False
    if "personaname" in m and m["personaname"] != payload.get("personaname"):
        return False
    if "game" in m:
        target_game = (payload.get("game") or "").lower()
        if m["game"].lower() not in target_game:
            return False
    if "new_state" in m and int(m["new_state"]) != payload.get("new_state"):
        return False
    if "old_state" in m and int(m["old_state"]) != payload.get("old_state"):
        return False
    if "between_hours" in m:
        start, end = m["between_hours"]
        now: datetime | None = payload.get("now")
        if now is None:
            return False
        hour = now.hour
        if start <= end:
            if not (start <= hour < end):
                return False
        else:
            if not (hour >= start or hour < end):
                return False
    return True


def _format_duration(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, _ = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return f"{seconds}s"


async def run_with_signals(config: TrackerConfig) -> None:
    """Convenience wrapper: install signal handlers and run."""
    setup_logging(config)
    engine = TrackerEngine(config)

    if sys.platform == "win32":
        # Windows doesn't support loop.add_signal_handler; use signal.signal instead.
        # Only SIGINT (Ctrl-C) is reliably deliverable on Windows.
        signal.signal(signal.SIGINT, lambda *_: engine.request_stop())
    else:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, engine.request_stop)
            except (NotImplementedError, RuntimeError):
                pass

    await engine.run()

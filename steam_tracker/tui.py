"""Rich-based live TUI dashboard."""
from __future__ import annotations

import asyncio
import signal
import sys
from collections import deque
from datetime import datetime, timezone
from typing import Deque

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .config import TrackerConfig
from .database import Database
from .models import PersonaState
from .tracker import TrackerEngine, setup_logging


PERSONA_STYLES = {
    PersonaState.OFFLINE: "grey50",
    PersonaState.ONLINE: "bold green",
    PersonaState.BUSY: "bold red",
    PersonaState.AWAY: "bold yellow",
    PersonaState.SNOOZE: "bold blue",
    PersonaState.LOOKING_TO_TRADE: "bold cyan",
    PersonaState.LOOKING_TO_PLAY: "bold magenta",
}

EVENT_STYLES = {
    "engine_started": "bold cyan",
    "engine_stopped": "bold red",
    "initialised": "dim",
    "status_change": "yellow",
    "game_started": "bold green",
    "game_stopped": "bold red",
    "profile_change": "bold magenta",
}


class Dashboard:
    def __init__(self, config: TrackerConfig, *, max_events: int = 50) -> None:
        self.config = config
        self.events: Deque[dict] = deque(maxlen=max_events)
        self.console = Console()

    async def on_event(self, event: dict) -> None:
        event["_received_at"] = datetime.now(timezone.utc)
        self.events.append(event)

    def _render_targets_table(self, profiles: list) -> Table:
        table = Table(
            title="Tracked Targets",
            title_style="bold cyan",
            expand=True,
            show_lines=False,
            header_style="bold white on grey23",
        )
        table.add_column("Name", overflow="fold", min_width=14)
        table.add_column("State", width=14)
        table.add_column("Game", overflow="fold")
        table.add_column("Country", width=8)
        table.add_column("SteamID", style="dim", width=18)

        for profile in profiles:
            persona = PersonaState(profile.personastate)
            state_style = PERSONA_STYLES.get(persona, "white")
            table.add_row(
                Text(profile.personaname or "?", style="bold"),
                Text(persona.label, style=state_style),
                profile.gameextrainfo or Text("--", style="dim"),
                profile.loccountrycode or Text("--", style="dim"),
                profile.steamid,
            )
        return table

    def _render_events_table(self) -> Table:
        table = Table(
            title="Live Events",
            title_style="bold cyan",
            expand=True,
            show_lines=False,
            header_style="bold white on grey23",
        )
        table.add_column("Time", width=8)
        table.add_column("Type", width=16)
        table.add_column("Detail", overflow="fold")
        for event in reversed(self.events):
            ts = event["_received_at"].strftime("%H:%M:%S")
            ev_type = event["type"]
            style = EVENT_STYLES.get(ev_type, "white")
            detail = self._format_event_detail(event)
            table.add_row(ts, Text(ev_type, style=style), detail)
        return table

    @staticmethod
    def _format_event_detail(event: dict) -> str:
        t = event["type"]
        name = event.get("personaname", event.get("steamid", "?"))
        if t == "engine_started":
            return f"Monitoring {event.get('targets')} target(s) every {event.get('interval')}s"
        if t == "engine_stopped":
            return "Engine stopped."
        if t == "initialised":
            return f"Baseline captured: {name}"
        if t == "status_change":
            return f"{name}: {event['old_state']} -> {event['new_state']}"
        if t == "game_started":
            return f"{name} started {event['game']}"
        if t == "game_stopped":
            dur = event.get("duration_seconds") or 0
            hours, rem = divmod(dur, 3600)
            mins, _ = divmod(rem, 60)
            time_str = f"{hours}h {mins}m" if hours else f"{mins}m"
            return f"{name} stopped {event['game']} ({time_str})"
        if t == "profile_change":
            return f"{name}: {event['field']} {event['old']!r} -> {event['new']!r}"
        return str(event)

    async def render_loop(self, db_path: str, stop_event: asyncio.Event) -> None:
        db = Database(db_path)
        await db.connect()
        try:
            with Live(console=self.console, refresh_per_second=2, screen=False) as live:
                while not stop_event.is_set():
                    profiles = []
                    for sid in self.config.target_users:
                        profile = await db.get_profile(sid)
                        if profile:
                            profiles.append(profile)
                    panels = Group(
                        Panel(
                            self._render_targets_table(profiles),
                            title="Steam Tracker v2",
                            subtitle=f"{len(profiles)}/{len(self.config.target_users)} known - Ctrl-C to exit",
                            border_style="cyan",
                        ),
                        self._render_events_table(),
                    )
                    live.update(panels)
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=1.0)
                    except asyncio.TimeoutError:
                        pass
        finally:
            await db.close()


async def run_dashboard(config: TrackerConfig) -> None:
    setup_logging(config)
    dashboard = Dashboard(config)
    engine = TrackerEngine(config, on_event=dashboard.on_event)
    stop_event = asyncio.Event()

    def request_stop() -> None:
        stop_event.set()
        engine.request_stop()

    if sys.platform == "win32":
        signal.signal(signal.SIGINT, lambda *_: request_stop())
    else:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, request_stop)
            except (NotImplementedError, RuntimeError):
                pass

    engine_task = asyncio.create_task(engine.run(), name="engine")
    render_task = asyncio.create_task(
        dashboard.render_loop(config.database_path, stop_event), name="render"
    )

    try:
        await asyncio.gather(engine_task, render_task)
    except (asyncio.CancelledError, KeyboardInterrupt):
        request_stop()
    finally:
        for task in (engine_task, render_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(engine_task, render_task, return_exceptions=True)

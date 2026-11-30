"""Live dashboard for `steam-tracker run`."""
from __future__ import annotations

import time
from typing import TYPE_CHECKING

from rich import box
from rich.cells import cell_len
from rich.console import Console, Group, RenderableType
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .. import __version__, fmt
from ..models import CLIENT_LABELS, PersonaState
from ..timeline import GAME_KINDS
from .theme import DASH, DOT, RING, state_label, state_style, tag_style, tag_text
from .widgets import PlainTable

if TYPE_CHECKING:  # pragma: no cover
    from ..engine import TargetView, Tracker, TrackerEvent


class Dashboard:
    def __init__(self, tracker: Tracker, console: Console, *, db_size=lambda: 0) -> None:
        self.tracker = tracker
        self.console = console
        self.db_size = db_size

    # ------------------------------------------------------------------ #
    def render(self) -> RenderableType:
        width, height = self.console.size
        now = time.time()
        views = self.tracker.views()

        header = self._header(now, width)
        footer = self._footer(now)
        # rows: header(1) + rule(1) + table header(2) + targets + gap(1) + events title(1) + events + rule(1) + footer(1)
        fixed = 9
        available = max(6, height - fixed)
        target_rows = min(len(views), max(3, available - 4))
        event_rows = max(3, available - target_rows)

        parts: list[RenderableType] = [
            header,
            Rule(style="rule"),
            self._targets(views[:target_rows], width, now, hidden=len(views) - target_rows),
            Text(""),
            self._events(event_rows, width, now),
            Rule(style="rule"),
            footer,
        ]
        return Group(*parts)

    # ------------------------------------------------------------------ #
    def _header(self, now: float, width: int) -> Table:
        status = self.tracker.status
        grid = PlainTable.grid(expand=True)
        grid.add_column(no_wrap=True)
        grid.add_column(justify="right", no_wrap=True)
        left = Text()
        left.append("STEAM TRACKER", style="title")
        left.append(f"  v{__version__}", style="muted")

        right = Text()
        if status.fatal:
            right.append(f"{DOT} stopped", style="bad")
        elif status.consecutive_failures:
            right.append(f"{DOT} reconnecting", style="warn")
        elif status.polls:
            right.append(f"{DOT} live", style="ok")
        else:
            right.append(f"{RING} starting", style="muted")
        count = len(self.tracker.config.target_users)
        right.append(f"   {count} profile{'s' if count != 1 else ''}", style="muted")
        right.append(f" · every {self.tracker.config.poll_interval}s", style="muted")
        if status.next_poll_at and not status.fatal:
            remaining = max(0, int(status.next_poll_at - now))
            right.append(f" · next {remaining}s", style="muted")
        grid.add_row(left, right)
        return grid

    def _targets(self, views: list[TargetView], width: int, now: float, hidden: int = 0) -> Table:
        show_for = width >= 70
        show_today = width >= 82
        show_local = width >= 96
        show_client = width >= 108

        table = PlainTable(
            box=box.SIMPLE_HEAD,
            show_edge=False,
            pad_edge=False,
            header_style="muted",
            expand=True,
            padding=(0, 1),
        )
        table.add_column("  Profile", ratio=3, no_wrap=True, overflow="ellipsis", min_width=12)
        table.add_column("Status", no_wrap=True, min_width=9)
        table.add_column("Activity", ratio=5, no_wrap=True, overflow="ellipsis", min_width=10)
        if show_for:
            table.add_column("For", justify="right", no_wrap=True, min_width=7)
        if show_today:
            table.add_column("Today", justify="right", no_wrap=True, min_width=7)
        if show_client:
            table.add_column("Client", no_wrap=True, min_width=8)
        if show_local:
            table.add_column("Local time", no_wrap=True, min_width=10)

        if not views:
            table.add_row(Text("No profiles yet. Add one with: steam-tracker add <profile>", style="muted"), "", "")
            return table

        for v in views:
            row = self._target_row(v, now)
            player = Text.assemble(row["dot"], " ", row["name"])
            cells = [player, row["status"], row["activity"]]
            if show_for:
                cells.append(row["for"])
            if show_today:
                cells.append(row["today"])
            if show_client:
                cells.append(row["client"])
            if show_local:
                cells.append(row["local"])
            table.add_row(*cells)
        if hidden > 0:
            table.add_row(Text(f"  … {hidden} more (enlarge the window)", style="muted"), "", "")
        return table

    @staticmethod
    def _target_row(v: TargetView, now: float) -> dict[str, Text]:
        muted = lambda s: Text(s, style="muted")  # noqa: E731
        name = Text(v.name, style="bold" if v.public and v.state and v.state.is_online else "")
        if v.banned:
            name.append(" BAN", style="bad")

        if not v.seen:
            return {"dot": muted(RING), "name": muted(v.name), "status": muted("Waiting…"), "activity": muted(DASH),
                    "for": muted(DASH), "today": muted(DASH), "client": muted(DASH), "local": muted(DASH)}
        if not v.found:
            return {"dot": Text(RING, style="bad"), "name": name, "status": Text("Not found", style="bad"),
                    "activity": muted("Steam returned no data"), "for": muted(DASH), "today": muted(DASH),
                    "client": muted(DASH), "local": muted(DASH)}

        in_game = bool(v.game)
        if not v.public:
            dot, status, activity = muted(RING), muted("Private"), muted("presence hidden by privacy settings")
        else:
            style = state_style(v.state, in_game)
            online = v.state is not None and v.state.is_online
            dot = Text(DOT if online else RING, style=style)
            status = Text(state_label(v.state, in_game), style=style)
            if in_game:
                activity = Text(v.game or "")
                if v.together:
                    activity.append(f" · with {', '.join(v.together)}", style="tag.together")
            elif v.state is PersonaState.OFFLINE:
                activity = muted(f"last online {fmt.ago(v.last_online, now)}" if v.last_online else DASH)
            else:
                activity = muted(DASH)
            last = v.hidden_last
            if last and now - last["end"] < 12 * 3600 and not in_game:
                # Play while appearing offline (found from the library playtime) goes first: it is
                # newer and says more than "last online".
                note = Text(f"played {last['game'] or 'a game'} while appearing offline {fmt.ago(last['end'], now)}", style="tag.hidden")
                if activity.plain and activity.plain != DASH:
                    note.append(" · ", style="muted")
                    note.append_text(activity)
                activity = note

        if v.since is not None and v.public:
            text = fmt.duration(now - v.since)
            for_cell = Text(text) if v.since_exact else muted(f"≥{text}")
        else:
            for_cell = muted(DASH)
        today = Text(fmt.duration(v.today_online)) if v.today_online >= 60 else muted(DASH)
        client = Text(CLIENT_LABELS.get(v.client or "", "")) if v.client else muted(DASH)

        if v.tz is not None and v.tz.usable and v.tz.local_offset is not None:
            local_dt = time.gmtime(now + v.tz.local_offset * 3600)
            local = Text(time.strftime("%H:%M", local_dt))
            local.append(f" {v.tz.label}", style="muted")
        else:
            local = muted(DASH)
        return {"dot": dot, "name": name, "status": status, "activity": activity,
                "for": for_cell, "today": today, "client": client, "local": local}

    def _events(self, rows: int, width: int, now: float) -> RenderableType:
        events = self.tracker.recent_events(rows * 3)
        if not self.tracker.config.show_games:
            events = [e for e in events if e.kind not in GAME_KINDS]  # game details are off
        events = events[:rows]
        title = Text("RECENT ACTIVITY", style="title")
        if not events:
            return Group(title, Text("Waiting for changes…", style="muted"))
        stamps = [fmt.stamp(e.at, now) for e in events]
        stamp_w = max(cell_len(s) for s in stamps)
        name_w = min(max((cell_len(e.name) for e in events), default=0), max(10, width // 5))
        lines = [title]
        for stamp, event in zip(stamps, events):
            line = Text(no_wrap=True, overflow="ellipsis")
            line.append(stamp.ljust(stamp_w), style="muted")
            line.append("  ")
            line.append(f"{tag_text(event.kind):<8}", style=tag_style(event.kind))
            line.append(" ")
            if name_w:
                name = Text(event.name or "", style="bold")
                name.truncate(name_w, overflow="ellipsis", pad=True)
                line.append_text(name)
                line.append("  ")
            line.append(event.text, style="muted" if event.kind in ("info", "started", "playtime") else "")
            line.truncate(width, overflow="ellipsis")
            lines.append(line)
        return Group(*lines)

    def _footer(self, now: float) -> Text:
        status = self.tracker.status
        stats = getattr(self.tracker.client, "stats", None)
        text = Text(style="muted")
        if status.fatal:
            text.append(status.fatal, style="bad")
            return text
        if status.consecutive_failures:
            wait = max(0, int((status.next_poll_at or now) - now))
            reason = (status.last_error or "Steam API unreachable")[:80]
            text.append(
                f"{reason} ({status.consecutive_failures}×) · retrying in {fmt.duration(wait)} · ",
                style="warn",
            )
        if status.last_poll_at:
            text.append(f"Last poll {fmt.clock(status.last_poll_at)}")
            if status.last_poll_seconds is not None:
                text.append(f" ({status.last_poll_seconds:.1f}s)")
        else:
            text.append("Connecting to Steam…")
        if stats is not None:
            text.append(f" · API calls today {stats.requests_today:,}")
        size = self.db_size()
        if size:
            text.append(f" · DB {size / 1_048_576:.1f} MB")
        text.append(" · Ctrl+C to quit")
        return text


def format_event_line(event: TrackerEvent) -> Text:
    """Plain one-line rendering used by headless mode."""
    line = Text()
    line.append(fmt.to_display(event.at).strftime("%Y-%m-%d %H:%M:%S"), style="muted")
    line.append("  ")
    line.append(f"{tag_text(event.kind):<8}", style=tag_style(event.kind))
    line.append("  ")
    if event.name:
        line.append(event.name, style="bold")
        line.append("  ")
    line.append(event.text)
    return line

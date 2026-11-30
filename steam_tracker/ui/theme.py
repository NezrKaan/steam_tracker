"""Visual language for every screen.

Colours are the terminal's own ANSI palette (so they follow light *and* dark
themes) and every colour is paired with text or a glyph, so nothing depends on
colour alone. Secondary information uses `dim`, which works on any theme.
"""
from __future__ import annotations

from rich.console import Console
from rich.theme import Theme

from ..models import PersonaState

THEME = Theme(
    {
        "title": "bold",
        "muted": "dim",
        "label": "dim",
        "accent": "cyan",
        "rule": "dim",
        "ok": "green",
        "warn": "yellow",
        "bad": "red",
        "chart": "cyan",
        "chart.empty": "dim",
        "state.ingame": "green",
        "state.online": "cyan",
        "state.busy": "red",
        "state.away": "yellow",
        "state.snooze": "yellow",
        "state.offline": "dim",
        "state.private": "dim",
        "state.unknown": "dim",
        "tag.play": "green",
        "tag.stop": "green dim",
        "tag.status": "cyan",
        "tag.profile": "magenta",
        "tag.bans": "red",
        "tag.level": "yellow",
        "tag.friends": "blue",
        "tag.library": "blue",
        "tag.playtime": "blue dim",
        "tag.achievements": "yellow",
        "tag.alert": "bold yellow",
        "tag.error": "red",
        "tag.info": "dim",
        "tag.new": "cyan",
        "tag.started": "dim",
        "tag.together": "magenta",
        "tag.hidden": "green",
        "tag.gap": "dim",
    }
)

TAGS = {
    "play": "PLAY",
    "stop": "STOP",
    "status": "STATUS",
    "profile": "PROFILE",
    "bans": "BANS",
    "level": "LEVEL",
    "friends": "FRIENDS",
    "library": "LIBRARY",
    "playtime": "PLAYTIME",
    "achievements": "ACHIEV",
    "alert": "ALERT",
    "error": "ERROR",
    "info": "INFO",
    "new": "TRACK",
    "started": "START",
    "together": "TOGETHER",
    "hidden": "HIDDEN",
    "gap": "NO DATA",
}

DOT = "●"
RING = "○"
DASH = "—"


def make_console(**kwargs) -> Console:
    return Console(theme=THEME, highlight=False, **kwargs)


def state_style(state: PersonaState | None, in_game: bool = False) -> str:
    if state is None:
        return "state.unknown"
    if in_game and state.is_online:
        return "state.ingame"
    return {
        PersonaState.OFFLINE: "state.offline",
        PersonaState.ONLINE: "state.online",
        PersonaState.BUSY: "state.busy",
        PersonaState.AWAY: "state.away",
        PersonaState.SNOOZE: "state.snooze",
        PersonaState.LOOKING_TO_TRADE: "state.online",
        PersonaState.LOOKING_TO_PLAY: "state.online",
    }[state]


def state_label(state: PersonaState | None, in_game: bool = False) -> str:
    if state is None:
        return "Unknown"
    if in_game and state.is_online:
        return "In game"
    return state.label


def tag_style(kind: str) -> str:
    return f"tag.{kind}" if f"tag.{kind}" in THEME.styles else "tag.info"


def tag_text(kind: str) -> str:
    return TAGS.get(kind, kind.upper()[:8])

"""Domain models: persona states, client types and a typed view over Steam player data."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class PersonaState(IntEnum):
    OFFLINE = 0
    ONLINE = 1
    BUSY = 2
    AWAY = 3
    SNOOZE = 4
    LOOKING_TO_TRADE = 5
    LOOKING_TO_PLAY = 6

    @classmethod
    def parse(cls, value: Any) -> PersonaState:
        try:
            return cls(int(value))
        except (TypeError, ValueError):
            return cls.OFFLINE

    @property
    def label(self) -> str:
        return _STATE_LABELS[self]

    @property
    def is_online(self) -> bool:
        return self is not PersonaState.OFFLINE

    @property
    def activity_weight(self) -> float:
        """How strongly this state indicates a human at the keyboard (0..1).

        Steam switches to Away after a few minutes without input and to Snooze after a
        long idle period, so those states carry little evidence of real activity.
        """
        return _ACTIVITY_WEIGHTS[self]


_STATE_LABELS = {
    PersonaState.OFFLINE: "Offline",
    PersonaState.ONLINE: "Online",
    PersonaState.BUSY: "Busy",
    PersonaState.AWAY: "Away",
    PersonaState.SNOOZE: "Snooze",
    PersonaState.LOOKING_TO_TRADE: "Looking to trade",
    PersonaState.LOOKING_TO_PLAY: "Looking to play",
}

_ACTIVITY_WEIGHTS = {
    PersonaState.OFFLINE: 0.0,
    PersonaState.ONLINE: 1.0,
    PersonaState.BUSY: 1.0,
    PersonaState.AWAY: 0.3,
    PersonaState.SNOOZE: 0.05,
    PersonaState.LOOKING_TO_TRADE: 1.0,
    PersonaState.LOOKING_TO_PLAY: 1.0,
}

# EPersonaStateFlag bits (Steamworks SDK).
FLAG_HAS_RICH_PRESENCE = 1
FLAG_IN_JOINABLE_GAME = 2
FLAG_GOLDEN = 4
FLAG_REMOTE_PLAY_TOGETHER = 8
FLAG_CLIENT_WEB = 256
FLAG_CLIENT_MOBILE = 512
FLAG_CLIENT_TENFOOT = 1024
FLAG_CLIENT_VR = 2048
FLAG_LAUNCH_GAMEPAD = 4096
FLAG_LAUNCH_COMPAT_TOOL = 8192

CLIENT_LABELS = {
    "desktop": "Desktop",
    "mobile": "Mobile",
    "web": "Web",
    "bigpicture": "Big Picture",
    "vr": "VR",
}


def client_from_flags(flags: int | None, online: bool) -> str | None:
    """Map persona-state flags to the client the user is signed in with."""
    if not online or flags is None:
        return None
    if flags & FLAG_CLIENT_VR:
        return "vr"
    if flags & FLAG_CLIENT_TENFOOT:
        return "bigpicture"
    if flags & FLAG_CLIENT_MOBILE:
        return "mobile"
    if flags & FLAG_CLIENT_WEB:
        return "web"
    return "desktop"


VISIBILITY_LABELS = {1: "Private", 2: "Friends only", 3: "Public"}

_AVATAR_HASH_RE = re.compile(r"([0-9a-f]{40})", re.IGNORECASE)


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Player:
    """Typed, read-only view over a GetPlayerSummaries entry (raw dict kept for storage)."""

    raw: dict[str, Any] = field(repr=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Player:
        return cls(raw=dict(data))

    # -- identity --------------------------------------------------------- #
    @property
    def steamid(self) -> str:
        return str(self.raw.get("steamid", ""))

    @property
    def name(self) -> str:
        return str(self.raw.get("personaname") or self.steamid)

    @property
    def realname(self) -> str | None:
        return self.raw.get("realname") or None

    @property
    def profile_url(self) -> str:
        return self.raw.get("profileurl") or f"https://steamcommunity.com/profiles/{self.steamid}/"

    @property
    def avatar_url(self) -> str | None:
        return self.raw.get("avatarfull") or self.raw.get("avatar") or None

    @property
    def avatar_hash(self) -> str | None:
        if self.raw.get("avatarhash"):
            return str(self.raw["avatarhash"])
        match = _AVATAR_HASH_RE.search(self.avatar_url or "")
        return match.group(1).lower() if match else None

    # -- presence --------------------------------------------------------- #
    @property
    def visibility(self) -> int:
        return _int_or_none(self.raw.get("communityvisibilitystate")) or 1

    @property
    def is_public(self) -> bool:
        return self.visibility == 3

    @property
    def state(self) -> PersonaState:
        return PersonaState.parse(self.raw.get("personastate", 0))

    @property
    def flags(self) -> int | None:
        return _int_or_none(self.raw.get("personastateflags"))

    @property
    def client(self) -> str | None:
        return client_from_flags(self.flags, self.state.is_online)

    @property
    def game_id(self) -> str | None:
        value = self.raw.get("gameid")
        return str(value) if value not in (None, "", "0") else None

    @property
    def game_name(self) -> str | None:
        name = self.raw.get("gameextrainfo")
        if name:
            return str(name)
        return f"App {self.game_id}" if self.game_id else None

    @property
    def game_key(self) -> str | None:
        return self.game_id or self.raw.get("gameextrainfo") or None

    @property
    def in_game(self) -> bool:
        return self.game_key is not None

    @property
    def presence_key(self) -> tuple[int, str | None, str | None]:
        return (int(self.state), self.game_key, self.client)

    @property
    def lobby_id(self) -> str | None:
        """Steam lobby the player is in (only while in game, and only for some games)."""
        return _id_or_none(self.raw.get("lobbysteamid")) if self.in_game else None

    @property
    def server_id(self) -> str | None:
        """Game server the player is connected to (SteamID of the server, not an address)."""
        return _id_or_none(self.raw.get("gameserversteamid")) if self.in_game else None

    # -- profile ---------------------------------------------------------- #
    @property
    def country(self) -> str | None:
        return self.raw.get("loccountrycode") or None

    @property
    def region(self) -> str | None:
        return self.raw.get("locstatecode") or None

    @property
    def created(self) -> int | None:
        return _int_or_none(self.raw.get("timecreated"))

    @property
    def last_logoff(self) -> int | None:
        return _int_or_none(self.raw.get("lastlogoff"))


def _id_or_none(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text if text and text.strip("0") else None


# Fields compared between polls to detect profile edits, with display labels.
WATCHED_FIELDS: dict[str, str] = {
    "personaname": "Name",
    "realname": "Real name",
    "avatar": "Avatar",
    "profileurl": "Profile URL",
    "loccountrycode": "Country",
    "locstatecode": "Region",
    "loccityid": "City",
    "primaryclanid": "Primary group",
    "communityvisibilitystate": "Visibility",
}


def _watched_value(player: Player, field_name: str) -> Any:
    if field_name == "avatar":
        return player.avatar_hash
    value = player.raw.get(field_name)
    if field_name == "communityvisibilitystate":
        return VISIBILITY_LABELS.get(_int_or_none(value) or 1, str(value))
    return value if value not in ("",) else None


# Visible to everyone; all other watched fields are only returned for public profiles.
PUBLIC_FIELDS = ("personaname", "avatar", "profileurl", "communityvisibilitystate")


def profile_diff(old: Player, new: Player) -> dict[str, tuple[Any, Any]]:
    """Return {field: (old, new)} for watched profile fields that changed.

    When either snapshot is not public, fields that Steam hides for non-public
    profiles are skipped, so a visibility switch is reported once instead of as a
    burst of "Country: TR -> None" style noise.
    """
    both_public = old.is_public and new.is_public
    changes: dict[str, tuple[Any, Any]] = {}
    for field_name in WATCHED_FIELDS:
        if not both_public and field_name not in PUBLIC_FIELDS:
            continue
        before = _watched_value(old, field_name)
        after = _watched_value(new, field_name)
        if field_name == "avatar" and (before is None or after is None):
            continue  # no reliable hash available on one side
        if before != after:
            changes[field_name] = (before, after)
    return changes

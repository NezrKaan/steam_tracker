"""Data models and enums for Steam Tracker."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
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

    @property
    def label(self) -> str:
        return {
            self.OFFLINE: "Offline",
            self.ONLINE: "Online",
            self.BUSY: "Busy",
            self.AWAY: "Away",
            self.SNOOZE: "Snooze",
            self.LOOKING_TO_TRADE: "Trading",
            self.LOOKING_TO_PLAY: "Looking to Play",
        }[self]

    @property
    def color_hex(self) -> int:
        return {
            self.OFFLINE: 0x95A5A6,
            self.ONLINE: 0x2ECC71,
            self.BUSY: 0xE74C3C,
            self.AWAY: 0xF39C12,
            self.SNOOZE: 0x3498DB,
            self.LOOKING_TO_TRADE: 0x1ABC9C,
            self.LOOKING_TO_PLAY: 0x9B59B6,
        }[self]


class ProfileVisibility(IntEnum):
    PRIVATE = 1
    FRIENDS_ONLY = 2
    PUBLIC = 3


@dataclass
class SteamProfile:
    """Snapshot of a Steam profile at a point in time."""
    steamid: str
    personaname: str = ""
    realname: str | None = None
    avatar: str = ""
    avatarfull: str = ""
    profileurl: str = ""
    loccountrycode: str | None = None
    locstatecode: str | None = None
    loccityid: int | None = None
    primaryclanid: str | None = None
    timecreated: int | None = None
    personastate: int = 0
    communityvisibilitystate: int = 1
    profilestate: int = 0
    gameid: str | None = None
    gameextrainfo: str | None = None
    gameserverip: str | None = None
    lastlogoff: int | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> SteamProfile:
        return cls(
            steamid=data["steamid"],
            personaname=data.get("personaname", ""),
            realname=data.get("realname"),
            avatar=data.get("avatar", ""),
            avatarfull=data.get("avatarfull", ""),
            profileurl=data.get("profileurl", ""),
            loccountrycode=data.get("loccountrycode"),
            locstatecode=data.get("locstatecode"),
            loccityid=data.get("loccityid"),
            primaryclanid=data.get("primaryclanid"),
            timecreated=data.get("timecreated"),
            personastate=data.get("personastate", 0),
            communityvisibilitystate=data.get("communityvisibilitystate", 1),
            profilestate=data.get("profilestate", 0),
            gameid=data.get("gameid"),
            gameextrainfo=data.get("gameextrainfo"),
            gameserverip=data.get("gameserverip"),
            lastlogoff=data.get("lastlogoff"),
        )

    def diff_profile_fields(self, other: SteamProfile) -> dict[str, tuple[Any, Any]]:
        """Compare profile-meta fields (excluding presence/game) and return changed ones."""
        watched = [
            "personaname",
            "realname",
            "avatarfull",
            "profileurl",
            "loccountrycode",
            "locstatecode",
            "primaryclanid",
            "communityvisibilitystate",
        ]
        changes: dict[str, tuple[Any, Any]] = {}
        for field_name in watched:
            old = getattr(other, field_name)
            new = getattr(self, field_name)
            if old != new:
                changes[field_name] = (old, new)
        return changes


@dataclass
class TrackedUser:
    """Cached state for a monitored target."""
    steamid: str
    profile: SteamProfile
    current_session_started_at: float | None = None
    last_seen_at: float = field(default_factory=lambda: datetime.now(timezone.utc).timestamp())
    initialised: bool = False


@dataclass
class GameSession:
    steamid: str
    game_name: str
    game_id: str | None
    started_at: datetime
    ended_at: datetime | None = None
    duration_seconds: int | None = None

    def to_row(self) -> tuple:
        return (
            self.steamid,
            self.game_name,
            self.game_id,
            self.started_at.isoformat(),
            self.ended_at.isoformat() if self.ended_at else None,
            self.duration_seconds,
        )


@dataclass
class StatusEvent:
    steamid: str
    old_state: int
    new_state: int
    occurred_at: datetime

    def to_row(self) -> tuple:
        return (self.steamid, self.old_state, self.new_state, self.occurred_at.isoformat())


@dataclass
class ProfileChangeEvent:
    steamid: str
    field_name: str
    old_value: str | None
    new_value: str | None
    occurred_at: datetime

    def to_row(self) -> tuple:
        return (
            self.steamid,
            self.field_name,
            str(self.old_value) if self.old_value is not None else None,
            str(self.new_value) if self.new_value is not None else None,
            self.occurred_at.isoformat(),
        )

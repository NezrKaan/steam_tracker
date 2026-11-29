"""SteamID parsing and conversion.

Accepted inputs for a target:

* SteamID64            76561197960287930
* Profile URL          https://steamcommunity.com/profiles/76561197960287930
* Custom (vanity) URL  https://steamcommunity.com/id/gabelogannewell  or just  gabelogannewell
* SteamID2             STEAM_0:0:11101
* SteamID3             [U:1:22202]
* Friend code          22202   (the numeric account ID shown in the Steam friends UI)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

STEAMID64_BASE = 76561197960265728
_MAX_ACCOUNT_ID = 2**32 - 1

_RE_STEAM64 = re.compile(r"^7656119\d{10}$")
_RE_PROFILES_URL = re.compile(r"steamcommunity\.com/profiles/(\d{17})", re.IGNORECASE)
_RE_ID_URL = re.compile(r"steamcommunity\.com/id/([^/?#\s]+)", re.IGNORECASE)
_RE_STEAM2 = re.compile(r"^STEAM_[0-5]:([01]):(\d+)$", re.IGNORECASE)
_RE_STEAM3 = re.compile(r"^\[?U:1:(\d+)\]?$", re.IGNORECASE)
_RE_VANITY = re.compile(r"^[A-Za-z0-9_.-]{2,64}$")
_RE_DIGITS = re.compile(r"^\d{1,10}$")


def is_steamid64(value: str) -> bool:
    if not _RE_STEAM64.match(value):
        return False
    return 0 < int(value) - STEAMID64_BASE <= _MAX_ACCOUNT_ID


def account_id_to_steamid64(account_id: int) -> str:
    if not 0 < account_id <= _MAX_ACCOUNT_ID:
        raise ValueError(f"Account ID out of range: {account_id}")
    return str(STEAMID64_BASE + account_id)


def steamid64_to_account_id(steamid64: str | int) -> int:
    return int(steamid64) - STEAMID64_BASE


def to_steam2(steamid64: str | int) -> str:
    account_id = steamid64_to_account_id(steamid64)
    return f"STEAM_0:{account_id & 1}:{account_id >> 1}"


def to_steam3(steamid64: str | int) -> str:
    return f"[U:1:{steamid64_to_account_id(steamid64)}]"


@dataclass(frozen=True)
class TargetRef:
    """Result of parsing user input. Exactly one resolution path is tried in order:
    `steamid` (already final) -> `vanity` (needs API) -> `account_id` (offline fallback)."""

    raw: str
    steamid: str | None = None
    vanity: str | None = None
    account_id: int | None = None


def parse_target(text: str) -> TargetRef:
    """Parse any supported target notation. Raises ValueError for unusable input."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Empty target")

    match = _RE_PROFILES_URL.search(raw)
    if match:
        if not is_steamid64(match.group(1)):
            raise ValueError(f"Invalid SteamID64 in URL: {match.group(1)}")
        return TargetRef(raw, steamid=match.group(1))

    match = _RE_ID_URL.search(raw)
    if match:
        return TargetRef(raw, vanity=match.group(1))

    if is_steamid64(raw):
        return TargetRef(raw, steamid=raw)

    match = _RE_STEAM2.match(raw)
    if match:
        account_id = int(match.group(2)) * 2 + int(match.group(1))
        return TargetRef(raw, steamid=account_id_to_steamid64(account_id))

    match = _RE_STEAM3.match(raw)
    if match:
        return TargetRef(raw, steamid=account_id_to_steamid64(int(match.group(1))))

    if _RE_DIGITS.match(raw):
        # Could be a numeric custom URL *or* a friend code; try the vanity first.
        account_id = int(raw)
        return TargetRef(
            raw,
            vanity=raw,
            account_id=account_id if 0 < account_id <= _MAX_ACCOUNT_ID else None,
        )

    if _RE_VANITY.match(raw):
        return TargetRef(raw, vanity=raw)

    raise ValueError(f"Unrecognised Steam profile reference: {raw!r}")

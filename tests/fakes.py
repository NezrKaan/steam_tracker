"""In-memory stand-ins for the Steam Web API and the clock."""
from __future__ import annotations

from typing import Any

from steam_tracker.steam_api import ApiStats, SteamAPIError, TargetNotFound
from steam_tracker.steamid import account_id_to_steamid64, parse_target

A = "76561197960287930"
B = "76561198000000001"


def summary(
    steamid: str = A,
    name: str = "Alice",
    state: int = 1,
    game: str | None = None,
    gameid: str | None = None,
    flags: int = 0,
    visibility: int = 3,
    country: str | None = "TR",
    **extra: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "steamid": steamid,
        "personaname": name,
        "personastate": state,
        "personastateflags": flags,
        "communityvisibilitystate": visibility,
        "profileurl": f"https://steamcommunity.com/profiles/{steamid}/",
        "avatarfull": "https://avatars.steamstatic.com/" + "a" * 40 + "_full.jpg",
        "timecreated": 1_400_000_000,
    }
    if visibility == 3:
        if country:
            data["loccountrycode"] = country
        if game:
            data["gameextrainfo"] = game
            data["gameid"] = gameid or "730"
    data.update(extra)
    return data


class FakeClock:
    def __init__(self, start: float = 1_767_571_200.0) -> None:  # 2026-01-05 00:00 UTC
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


class FakeSteam:
    def __init__(self) -> None:
        self.summaries: dict[str, dict[str, Any]] = {}
        self.bans: dict[str, dict[str, Any]] = {}
        self.friends: dict[str, list[dict[str, Any]] | None] = {}
        self.library: dict[str, dict[str, Any] | None] = {}
        self.badges_data: dict[str, dict[str, Any] | None] = {}
        self.achievements: dict[tuple[str, int], list[dict[str, Any]] | None] = {}
        self.vanity: dict[str, str] = {}
        self.fail_next = 0
        self.interrupt_after: int | None = None
        self.calls: list[str] = []
        self.stats = ApiStats()

    # context-manager / lifecycle compatibility with SteamClient
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        pass

    def set(self, *players: dict[str, Any]) -> None:
        for p in players:
            self.summaries[p["steamid"]] = p

    def player_summaries(self, steamids):
        self.calls.append("summaries")
        self.stats.requests += 1
        if self.interrupt_after is not None and self.calls.count("summaries") > self.interrupt_after:
            raise KeyboardInterrupt
        if self.fail_next:
            self.fail_next -= 1
            raise SteamAPIError("Steam API unreachable (test)")
        return {sid: dict(self.summaries[sid]) for sid in steamids if sid in self.summaries}

    def player_bans(self, steamids):
        self.calls.append("bans")
        return {sid: self.bans[sid] for sid in steamids if sid in self.bans}

    def friend_list(self, steamid):
        self.calls.append("friends")
        return self.friends.get(steamid)

    def owned_games(self, steamid):
        self.calls.append("library")
        return self.library.get(steamid)

    def badges(self, steamid):
        self.calls.append("badges")
        return self.badges_data.get(steamid)

    def player_achievements(self, steamid, appid):
        self.calls.append(f"achievements:{appid}")
        return self.achievements.get((steamid, int(appid)))

    def resolve_target(self, text):
        try:
            ref = parse_target(text)
        except ValueError as exc:
            raise TargetNotFound(str(exc)) from exc
        if ref.steamid:
            return ref.steamid
        if ref.vanity and ref.vanity in self.vanity:
            return self.vanity[ref.vanity]
        if ref.account_id and account_id_to_steamid64(ref.account_id) in self.summaries:
            return account_id_to_steamid64(ref.account_id)
        raise TargetNotFound(f"No Steam profile found for {text!r}")

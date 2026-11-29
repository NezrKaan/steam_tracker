"""Steam Web API client (official endpoints only, public data only).

Endpoints used:
  ISteamUser/GetPlayerSummaries v2      presence, current game, client flags, profile
  ISteamUser/GetPlayerBans v1           VAC / game / community / trade bans
  ISteamUser/GetFriendList v1           friends + friend_since (public lists only)
  ISteamUser/ResolveVanityURL v1        custom URL -> SteamID64
  IPlayerService/GetOwnedGames v1       library, playtime per platform, last played
  IPlayerService/GetBadges v1           level, XP, badge count
  ISteamUserStats/GetPlayerAchievements v1  achievement unlock times
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import requests

from . import __version__
from .steamid import account_id_to_steamid64, parse_target

logger = logging.getLogger(__name__)

API_BASE = "https://api.steampowered.com"
BATCH_SIZE = 100
USER_AGENT = f"steam-tracker/{__version__} (+https://github.com/NezrKaan/steam_tracker)"


class SteamAPIError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class InvalidAPIKey(SteamAPIError):
    """Steam rejected the key (HTTP 403 without a JSON body)."""


class RateLimited(SteamAPIError):
    def __init__(self, message: str, retry_after: float) -> None:
        super().__init__(message, status=429)
        self.retry_after = retry_after


class PrivateData(SteamAPIError):
    """The requested data exists but is hidden by the user's privacy settings."""


class TargetNotFound(SteamAPIError):
    """A profile reference could not be resolved to a SteamID64."""


@dataclass
class ApiStats:
    requests: int = 0
    failures: int = 0
    requests_today: int = 0
    day: str = ""
    last_latency: float | None = None
    last_error: str | None = None
    last_ok_at: float | None = None
    by_method: dict[str, int] = field(default_factory=dict)


def _chunks(items: Sequence[str], size: int) -> Iterable[Sequence[str]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


class SteamClient:
    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 10.0,
        max_retries: int = 3,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not api_key:
            raise InvalidAPIKey("No Steam Web API key configured.")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self._sleep = sleep
        self._session = session or requests.Session()
        self._session.headers.setdefault("User-Agent", USER_AGENT)
        self._lock = threading.Lock()
        self.stats = ApiStats()

    # ------------------------------------------------------------------ #
    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> SteamClient:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ #
    def _count(self, method: str, ok: bool, latency: float | None, error: str | None) -> None:
        with self._lock:
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            if today != self.stats.day:
                self.stats.day = today
                self.stats.requests_today = 0
            self.stats.requests += 1
            self.stats.requests_today += 1
            self.stats.by_method[method] = self.stats.by_method.get(method, 0) + 1
            if latency is not None:
                self.stats.last_latency = latency
            if ok:
                self.stats.last_ok_at = time.time()
                self.stats.last_error = None
            else:
                self.stats.failures += 1
                self.stats.last_error = error

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(30.0, 1.5 * (2**attempt))

    def _call(
        self, interface: str, method: str, version: int, params: dict[str, Any]
    ) -> dict[str, Any]:
        url = f"{API_BASE}/{interface}/{method}/v{version}/"
        query = {"key": self.api_key, "format": "json", **params}
        last_error = "unknown error"
        for attempt in range(self.max_retries + 1):
            started = time.monotonic()
            try:
                resp = self._session.get(url, params=query, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = f"network error: {exc.__class__.__name__}"
                self._count(method, False, None, last_error)
                logger.warning("%s %s (attempt %d)", method, last_error, attempt + 1)
                if attempt < self.max_retries:
                    self._sleep(self._backoff(attempt))
                    continue
                raise SteamAPIError(f"Steam API unreachable ({last_error})") from exc

            latency = time.monotonic() - started
            status = resp.status_code

            if status == 200:
                try:
                    payload = resp.json()
                except ValueError as exc:
                    last_error = "invalid JSON"
                    self._count(method, False, latency, last_error)
                    if attempt < self.max_retries:
                        self._sleep(self._backoff(attempt))
                        continue
                    raise SteamAPIError(f"{method}: Steam returned invalid JSON", status=200) from exc
                self._count(method, True, latency, None)
                return payload if isinstance(payload, dict) else {}

            body: Any = None
            try:
                body = resp.json()
            except ValueError:
                body = None

            if status == 429:
                retry_after = _parse_retry_after(resp.headers.get("Retry-After"), self._backoff(attempt))
                last_error = "rate limited"
                self._count(method, False, latency, last_error)
                if attempt < self.max_retries:
                    logger.warning("Rate limited on %s, waiting %.0fs", method, retry_after)
                    self._sleep(min(retry_after, 60.0))
                    continue
                raise RateLimited(f"{method}: rate limited by Steam", retry_after)

            if status == 401 or (status == 403 and body is not None):
                self._count(method, True, latency, None)  # the API itself is healthy
                raise PrivateData(f"{method}: data is private", status=status)

            if status == 403:
                self._count(method, False, latency, "forbidden")
                raise InvalidAPIKey(
                    "Steam rejected the API key (HTTP 403). Check it at "
                    "https://steamcommunity.com/dev/apikey",
                    status=403,
                )

            if 500 <= status < 600:
                last_error = f"HTTP {status}"
                self._count(method, False, latency, last_error)
                if attempt < self.max_retries:
                    self._sleep(self._backoff(attempt))
                    continue
                raise SteamAPIError(f"{method}: Steam server error (HTTP {status})", status=status)

            message = ""
            if isinstance(body, dict):
                message = str(
                    body.get("playerstats", {}).get("error")
                    if isinstance(body.get("playerstats"), dict)
                    else body.get("error", "")
                )
            self._count(method, True, latency, None)
            raise SteamAPIError(f"{method}: HTTP {status} {message}".strip(), status=status)

        raise SteamAPIError(f"{method}: {last_error}")

    # ------------------------------------------------------------------ #
    # Endpoints
    # ------------------------------------------------------------------ #
    def player_summaries(self, steamids: Sequence[str]) -> dict[str, dict[str, Any]]:
        """Return {steamid: summary}. Missing IDs (deleted/invalid) are simply absent."""
        players: dict[str, dict[str, Any]] = {}
        unique = list(dict.fromkeys(str(s) for s in steamids))
        for chunk in _chunks(unique, BATCH_SIZE):
            data = self._call("ISteamUser", "GetPlayerSummaries", 2, {"steamids": ",".join(chunk)})
            for player in (data.get("response") or {}).get("players", []) or []:
                if player.get("steamid"):
                    players[str(player["steamid"])] = player
        return players

    def player_bans(self, steamids: Sequence[str]) -> dict[str, dict[str, Any]]:
        bans: dict[str, dict[str, Any]] = {}
        unique = list(dict.fromkeys(str(s) for s in steamids))
        for chunk in _chunks(unique, BATCH_SIZE):
            data = self._call("ISteamUser", "GetPlayerBans", 1, {"steamids": ",".join(chunk)})
            for entry in data.get("players", []) or []:
                sid = str(entry.get("SteamId") or entry.get("steamid") or "")
                if sid:
                    bans[sid] = entry
        return bans

    def friend_list(self, steamid: str) -> list[dict[str, Any]] | None:
        """Friends with `friend_since`; None when the list is private."""
        try:
            data = self._call(
                "ISteamUser", "GetFriendList", 1, {"steamid": steamid, "relationship": "friend"}
            )
        except PrivateData:
            return None
        return list((data.get("friendslist") or {}).get("friends", []) or [])

    def owned_games(self, steamid: str) -> dict[str, Any] | None:
        """Library with playtime; None when game details are private."""
        try:
            data = self._call(
                "IPlayerService",
                "GetOwnedGames",
                1,
                {
                    "steamid": steamid,
                    "include_appinfo": "true",
                    "include_played_free_games": "true",
                    "skip_unvetted_apps": "false",
                },
            )
        except PrivateData:
            return None
        response = data.get("response") or {}
        if "games" not in response and "game_count" not in response:
            return None  # Steam answers {"response": {}} for private libraries
        response.setdefault("games", [])
        return response

    def badges(self, steamid: str) -> dict[str, Any] | None:
        try:
            data = self._call("IPlayerService", "GetBadges", 1, {"steamid": steamid})
        except PrivateData:
            return None
        response = data.get("response") or {}
        return response or None

    def player_achievements(self, steamid: str, appid: int) -> list[dict[str, Any]] | None:
        """Achievements (with unlock times) for one game; None when unavailable."""
        try:
            data = self._call(
                "ISteamUserStats",
                "GetPlayerAchievements",
                1,
                {"steamid": steamid, "appid": int(appid), "l": "english"},
            )
        except PrivateData:
            return None
        except SteamAPIError as exc:
            if exc.status == 400:  # "Requested app has no stats"
                return None
            raise
        stats = data.get("playerstats") or {}
        if stats.get("success") is False:
            return None
        return list(stats.get("achievements", []) or [])

    def resolve_vanity(self, vanity: str) -> str | None:
        data = self._call("ISteamUser", "ResolveVanityURL", 1, {"vanityurl": vanity, "url_type": 1})
        response = data.get("response") or {}
        if response.get("success") == 1 and response.get("steamid"):
            return str(response["steamid"])
        return None

    def resolve_target(self, text: str) -> str:
        """Resolve any supported profile reference to a SteamID64."""
        try:
            ref = parse_target(text)
        except ValueError as exc:
            raise TargetNotFound(str(exc)) from exc
        if ref.steamid:
            return ref.steamid
        if ref.vanity:
            steamid = self.resolve_vanity(ref.vanity)
            if steamid:
                return steamid
        if ref.account_id:
            candidate = account_id_to_steamid64(ref.account_id)
            if candidate in self.player_summaries([candidate]):
                return candidate
        raise TargetNotFound(f"No Steam profile found for {text!r}")


def _parse_retry_after(value: str | None, default: float) -> float:
    if not value:
        return default
    try:
        return max(1.0, float(value))
    except ValueError:
        return default

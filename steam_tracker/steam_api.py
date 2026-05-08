"""Async Steam Web API client.

Wraps the small set of endpoints we need for presence monitoring:
  - ISteamUser/GetPlayerSummaries  (status, current game, profile)
  - ISteamUser/ResolveVanityURL    (resolve username -> steamid)
  - ISteamUser/GetFriendList       (optional friend tracking)
  - IPlayerService/GetOwnedGames   (optional library snapshot)

Includes connection pooling, retry-with-backoff, and chunked batch fetches
(Steam allows up to 100 steamids per GetPlayerSummaries call).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)

API_BASE = "https://api.steampowered.com"
SUMMARY_BATCH = 100
RETRY_BACKOFF = (1.0, 2.0, 4.0, 8.0)


class SteamAPIError(RuntimeError):
    pass


class SteamClient:
    def __init__(self, api_key: str, *, timeout: float = 10.0) -> None:
        self.api_key = api_key
        self._session: aiohttp.ClientSession | None = None
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    async def __aenter__(self) -> "SteamClient":
        self._session = aiohttp.ClientSession(timeout=self._timeout)
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._session is not None:
            await self._session.close()

    @property
    def session(self) -> aiohttp.ClientSession:
        if self._session is None:
            raise RuntimeError("SteamClient must be used as an async context manager")
        return self._session

    async def _get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        params = {"key": self.api_key, **params}
        url = f"{API_BASE}{path}"
        last_exc: Exception | None = None
        for attempt, backoff in enumerate(RETRY_BACKOFF):
            try:
                async with self.session.get(url, params=params) as resp:
                    if resp.status == 429:
                        retry_after = float(resp.headers.get("Retry-After", backoff))
                        logger.warning("Rate-limited by Steam, sleeping %.1fs", retry_after)
                        await asyncio.sleep(retry_after)
                        continue
                    if resp.status >= 500:
                        logger.warning("Steam %s on %s -- retrying", resp.status, path)
                        await asyncio.sleep(backoff)
                        continue
                    resp.raise_for_status()
                    return await resp.json()
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                last_exc = exc
                logger.warning("Network error on %s (attempt %d): %s", path, attempt + 1, exc)
                await asyncio.sleep(backoff)
        raise SteamAPIError(f"Failed {path} after {len(RETRY_BACKOFF)} attempts") from last_exc

    async def get_player_summaries(self, steamids: list[str]) -> list[dict[str, Any]]:
        if not steamids:
            return []
        chunks = [steamids[i : i + SUMMARY_BATCH] for i in range(0, len(steamids), SUMMARY_BATCH)]
        tasks = [
            self._get_json(
                "/ISteamUser/GetPlayerSummaries/v2/",
                {"steamids": ",".join(chunk)},
            )
            for chunk in chunks
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        players: list[dict[str, Any]] = []
        for result in results:
            if isinstance(result, BaseException):
                logger.error("Batch fetch failed: %s", result)
                continue
            players.extend(result.get("response", {}).get("players", []))
        return players

    async def resolve_vanity_url(self, vanity: str) -> str | None:
        cleaned = vanity.strip()
        if "/" in cleaned:
            cleaned = cleaned.rstrip("/").split("/")[-1]
        if cleaned.isdigit() and len(cleaned) == 17:
            return cleaned
        try:
            data = await self._get_json(
                "/ISteamUser/ResolveVanityURL/v1/", {"vanityurl": cleaned}
            )
        except SteamAPIError:
            return None
        response = data.get("response", {})
        if response.get("success") == 1:
            return response.get("steamid")
        return None

    async def get_friend_list(self, steamid: str) -> list[dict[str, Any]]:
        try:
            data = await self._get_json(
                "/ISteamUser/GetFriendList/v1/",
                {"steamid": steamid, "relationship": "friend"},
            )
        except SteamAPIError:
            return []
        return data.get("friendslist", {}).get("friends", [])

    async def get_owned_games(self, steamid: str) -> list[dict[str, Any]]:
        try:
            data = await self._get_json(
                "/IPlayerService/GetOwnedGames/v1/",
                {
                    "steamid": steamid,
                    "include_appinfo": "1",
                    "include_played_free_games": "1",
                },
            )
        except SteamAPIError:
            return []
        return data.get("response", {}).get("games", [])

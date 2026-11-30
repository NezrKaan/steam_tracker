"""Deep data collection: bans, level, friends, library and achievements.

Pure `normalize_*` / `fetch_*` helpers are shared by the live tracker and the
one-shot `report` command; `DeepCollector` adds persistence and change detection
for tracked profiles.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .database import Database
from .steam_api import SteamAPIError, SteamClient

logger = logging.getLogger(__name__)

PLAYTIME_EVENT_MIN = 5  # minutes; smaller library playtime deltas are logged but not announced
FRIEND_COUNTRY_LIMIT = 500  # friends looked up for the country counts (5 requests of 100)
FRIEND_COUNTRY_EVERY = 86400  # seconds between friend-country refreshes


# --------------------------------------------------------------------------- #
# Normalisation
# --------------------------------------------------------------------------- #
def normalize_bans(entry: dict[str, Any] | None) -> dict[str, Any] | None:
    if not entry:
        return None
    return {
        "vac": bool(entry.get("VACBanned")),
        "vac_count": int(entry.get("NumberOfVACBans") or 0),
        "game_bans": int(entry.get("NumberOfGameBans") or 0),
        "community": bool(entry.get("CommunityBanned")),
        "economy": str(entry.get("EconomyBan") or "none"),
        "days_since_last": int(entry.get("DaysSinceLastBan") or 0),
    }


def bans_clean(bans: dict[str, Any] | None) -> bool:
    return bool(bans) and not (
        bans["vac_count"] or bans["game_bans"] or bans["community"] or bans["economy"] not in ("none", "")
    )


def normalize_level(badges: dict[str, Any] | None) -> dict[str, Any] | None:
    if not badges or "player_level" not in badges:
        return None
    return {
        "level": int(badges.get("player_level") or 0),
        "xp": int(badges.get("player_xp") or 0),
        "xp_to_next": int(badges.get("player_xp_needed_to_level_up") or 0),
        "badges": len(badges.get("badges") or []),
    }


def normalize_friends(friends: list[dict[str, Any]] | None) -> dict[str, Any]:
    if friends is None:
        return {"private": True, "friends": {}}
    return {
        "private": False,
        "friends": {str(f["steamid"]): int(f.get("friend_since") or 0) for f in friends if f.get("steamid")},
    }


def normalize_library(response: dict[str, Any] | None) -> dict[str, Any]:
    if response is None:
        return {"private": True, "count": 0, "games": {}}
    games: dict[str, list[Any]] = {}
    for g in response.get("games", []) or []:
        appid = g.get("appid")
        if appid is None:
            continue
        games[str(appid)] = [
            g.get("name") or f"App {appid}",
            int(g.get("playtime_forever") or 0),
            int(g.get("playtime_2weeks") or 0),
            int(g.get("rtime_last_played") or 0),
            int(g.get("playtime_windows_forever") or 0),
            int(g.get("playtime_mac_forever") or 0),
            int(g.get("playtime_linux_forever") or 0),
            int(g.get("playtime_deck_forever") or 0),
            1 if g.get("has_community_visible_stats") else 0,
        ]
    return {"private": False, "count": int(response.get("game_count") or len(games)), "games": games}


def count_friend_countries(summaries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Aggregate counts only: how many friends list each country (and, for countries with
    several timezones, each state/province). Nothing about the individual friends is kept."""
    from .analysis.geo import REGION_ZONES

    countries: dict[str, int] = {}
    regions: dict[str, int] = {}
    for data in summaries.values():
        country = str(data.get("loccountrycode") or "").upper()
        if not country:
            continue
        countries[country] = countries.get(country, 0) + 1
        state = str(data.get("locstatecode") or "").upper()
        if state and (country, state) in REGION_ZONES:
            key = f"{country}-{state}"
            regions[key] = regions.get(key, 0) + 1
    return {
        "checked": len(summaries),
        "with_country": sum(countries.values()),
        "countries": dict(sorted(countries.items(), key=lambda kv: (-kv[1], kv[0]))),
        "regions": dict(sorted(regions.items(), key=lambda kv: (-kv[1], kv[0]))[:40]),
    }


def last_played_points(library: dict[str, Any]) -> list[tuple[str, float]]:
    points = []
    for appid, entry in (library.get("games") or {}).items():
        last = int(entry[3] or 0)
        if last > 0:
            points.append((f"{appid}:{last}", float(last)))
    return points


def achievement_candidates(library: dict[str, Any], limit: int, exclude: set[str] | None = None) -> list[int]:
    """Most-played games that expose achievements, best evidence first."""
    exclude = exclude or set()
    rows = [
        (int(appid), entry)
        for appid, entry in (library.get("games") or {}).items()
        if entry[8] and entry[1] > 0 and appid not in exclude
    ]
    rows.sort(key=lambda r: (r[1][3], r[1][1]), reverse=True)  # recently played, then playtime
    return [appid for appid, _ in rows[:limit]]


def fetch_achievements(
    client: SteamClient, steamid: str, appid: int
) -> tuple[list[tuple[str, float, str]], int] | None:
    """[(apiname, unlocktime, display name)] for unlocked achievements, plus total count."""
    achievements = client.player_achievements(steamid, appid)
    if achievements is None:
        return None
    unlocked = [
        (str(a.get("apiname")), float(a.get("unlocktime") or 0), str(a.get("name") or a.get("apiname")))
        for a in achievements
        if a.get("achieved") and a.get("unlocktime")
    ]
    return unlocked, len(achievements)


# --------------------------------------------------------------------------- #
# Live collector with persistence + change detection
# --------------------------------------------------------------------------- #
@dataclass
class DeepEvent:
    steamid: str
    kind: str
    text: str
    level: str = "info"
    data: dict[str, Any] = field(default_factory=dict)


class DeepCollector:
    def __init__(
        self,
        client: SteamClient,
        db: Database,
        *,
        achievement_games: int = 30,
        emit: Callable[[DeepEvent, float], None] | None = None,
    ) -> None:
        self.client = client
        self.db = db
        self.achievement_games = achievement_games
        self._emit = emit or (lambda event, at: None)
        self.queues: dict[str, list[int]] = {}
        self._suspect: set[tuple[str, str]] = set()

    def _plausible(self, steamid: str, kind: str, before: int, after: int) -> bool:
        """Steam occasionally returns empty/partial lists. A sudden drop of more than half is
        only accepted if the next refresh confirms it."""
        key = (steamid, kind)
        if before >= 6 and after < before / 2:
            if key not in self._suspect:
                self._suspect.add(key)
                logger.warning("%s for %s dropped from %d to %d; waiting for confirmation", kind, steamid, before, after)
                return False
        self._suspect.discard(key)
        return True

    def _event(self, event: DeepEvent, at: float, store: bool = True) -> None:
        if store:
            self.db.add_event(event.steamid, event.kind, event.text, at, event.data or None)
        self._emit(event, at)

    # -- bans ------------------------------------------------------------ #
    def refresh_bans(self, steamids: list[str], now: float) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        if not steamids:
            return result
        for sid, entry in self.client.player_bans(steamids).items():
            current = normalize_bans(entry)
            if current is None:
                continue
            result[sid] = current
            previous = self.db.get_snapshot(sid, "bans")
            if previous:
                for text in _ban_changes(previous[0], current):
                    self._event(DeepEvent(sid, "bans", text, level="warn"), now)
            self.db.put_snapshot(sid, "bans", current, now)
        return result

    # -- level ----------------------------------------------------------- #
    def refresh_level(self, steamid: str, now: float) -> dict[str, Any] | None:
        current = normalize_level(self.client.badges(steamid))
        if current is None:
            return None
        previous = self.db.get_snapshot(steamid, "level")
        if previous and previous[0].get("level") != current["level"]:
            old = previous[0].get("level")
            self._event(
                DeepEvent(steamid, "level", f"Level {old} → {current['level']}", data={"old": old, "new": current["level"]}),
                now,
            )
        self.db.put_snapshot(steamid, "level", current, now)
        return current

    # -- friends --------------------------------------------------------- #
    def refresh_friends(self, steamid: str, now: float) -> dict[str, Any]:
        current = normalize_friends(self.client.friend_list(steamid))
        previous = self.db.get_snapshot(steamid, "friends")
        if previous:
            old = previous[0]
            if old.get("private") != current["private"]:
                state = "private" if current["private"] else "public"
                self._event(DeepEvent(steamid, "friends", f"Friend list is now {state}"), now)
            elif not current["private"]:
                if not self._plausible(steamid, "friends", len(old.get("friends", {})), len(current["friends"])):
                    return old
                added = sorted(set(current["friends"]) - set(old.get("friends", {})))
                removed = sorted(set(old.get("friends", {})) - set(current["friends"]))
                if added or removed:
                    names = self._names(added + removed)
                    for sid in added[:10]:
                        self._event(
                            DeepEvent(steamid, "friends", f"Added friend {names.get(sid, sid)}", data={"friend": sid, "change": "added"}),
                            now,
                        )
                    for sid in removed[:10]:
                        self._event(
                            DeepEvent(steamid, "friends", f"Removed friend {names.get(sid, sid)}", data={"friend": sid, "change": "removed"}),
                            now,
                        )
                    hidden = max(0, len(added) - 10) + max(0, len(removed) - 10)
                    if hidden:
                        self._event(DeepEvent(steamid, "friends", f"…and {hidden} more friend changes"), now)
        self.db.put_snapshot(steamid, "friends", current, now)
        return current

    def refresh_friend_countries(self, steamid: str, now: float, *, force: bool = False) -> dict[str, Any] | None:
        """Country counts of the friend list, refreshed at most once a day."""
        current = self.db.get_snapshot(steamid, "friend_countries")
        if current and not force and now - current[1] < FRIEND_COUNTRY_EVERY:
            return current[0]
        friends = self.db.get_snapshot(steamid, "friends")
        if not friends or friends[0].get("private") or not friends[0].get("friends"):
            return current[0] if current else None
        # newest friendships first: they say most about where the person is now
        ordered = sorted(friends[0]["friends"].items(), key=lambda kv: kv[1] or 0, reverse=True)
        ids = [sid for sid, _since in ordered[:FRIEND_COUNTRY_LIMIT]]
        counts = count_friend_countries(self.client.player_summaries(ids))
        counts["friends"] = len(friends[0]["friends"])
        self.db.put_snapshot(steamid, "friend_countries", counts, now)
        return counts

    def _names(self, steamids: list[str]) -> dict[str, str]:
        if not steamids:
            return {}
        try:
            summaries = self.client.player_summaries(steamids[:100])
        except SteamAPIError:
            return {}
        return {sid: str(data.get("personaname") or sid) for sid, data in summaries.items()}

    # -- library --------------------------------------------------------- #
    def refresh_library(self, steamid: str, now: float) -> dict[str, Any]:
        current = normalize_library(self.client.owned_games(steamid))
        previous = self.db.get_snapshot(steamid, "library")
        old = previous[0] if previous else None
        games = current["games"]

        if old is not None and old.get("private") != current["private"]:
            state = "private" if current["private"] else "public"
            self._event(DeepEvent(steamid, "library", f"Game details are now {state}"), now)

        if not current["private"]:
            old_games = (old or {}).get("games") or {}
            if old_games and not self._plausible(steamid, "library", len(old_games), len(games)):
                return old  # type: ignore[return-value]
            # Games missing from one response are kept (Steam omits titles intermittently).
            for appid, entry in old_games.items():
                games.setdefault(appid, entry)
            self.db.add_activity_points(steamid, "last_played", last_played_points(current))
            if old is None or old.get("private"):
                # Baseline: remember playtime so later deltas can be measured.
                self.db.log_playtime(steamid, [(int(a), e[1]) for a, e in games.items() if e[1] > 0], now)
                done = set(self._achievement_state(steamid))
                self.queues[steamid] = achievement_candidates(current, self.achievement_games, exclude=done)
            else:
                new_apps = [a for a in games if a not in old_games]
                if new_apps:
                    names = [games[a][0] for a in new_apps]
                    text = f"Added to library: {', '.join(names[:3])}" + (
                        f" (+{len(names) - 3} more)" if len(names) > 3 else ""
                    )
                    self._event(DeepEvent(steamid, "library", text, data={"appids": new_apps[:50]}), now)
                changed: list[tuple[int, int]] = []
                first_play: list[tuple[int, int]] = []
                since_last = now - previous[1] if previous else float("inf")
                queue = self.queues.setdefault(steamid, [])
                for appid, entry in games.items():
                    before = old_games.get(appid)
                    before_minutes = int(before[1]) if before else 0
                    if entry[1] != before_minutes:
                        changed.append((int(appid), entry[1]))
                        # First play of a game: record the zero it started from, so the
                        # first session can be measured like any later one.
                        if before_minutes == 0 and (before is not None or entry[1] * 60 <= since_last + 7200):
                            first_play.append((int(appid), 0))
                        delta = entry[1] - before_minutes
                        if before is not None and delta >= PLAYTIME_EVENT_MIN:
                            self._event(
                                DeepEvent(
                                    steamid,
                                    "playtime",
                                    f"Steam playtime +{_minutes(delta)} in {entry[0]}",
                                    data={"appid": int(appid), "minutes": delta, "game": entry[0]},
                                ),
                                now,
                            )
                    last_changed = not before or int(before[3] or 0) != int(entry[3] or 0)
                    if entry[8] and last_changed and int(entry[3] or 0) > 0 and int(appid) not in queue:
                        queue.append(int(appid))
                if first_play and previous:
                    self.db.log_playtime(steamid, first_play, previous[1])
                if changed:
                    self.db.log_playtime(steamid, changed, now)
            # Every successful read is a reference point: playtime unchanged since then.
            self.db.log_library_check(steamid, now)
        self.db.put_snapshot(steamid, "library", current, now)
        return current

    # -- achievements ---------------------------------------------------- #
    def _achievement_state(self, steamid: str) -> dict[str, Any]:
        snap = self.db.get_snapshot(steamid, "achievements")
        return dict(snap[0]) if snap else {}

    def resume_queue(self, steamid: str) -> None:
        """After a restart, continue an unfinished initial achievement scan."""
        library = self.db.get_snapshot(steamid, "library")
        if not library or library[0].get("private"):
            return
        done = set(self._achievement_state(steamid))
        pending = achievement_candidates(library[0], self.achievement_games, exclude=done)
        if pending:
            self.queues[steamid] = pending

    def process_achievements(self, steamid: str, now: float, max_calls: int = 5) -> int:
        queue = self.queues.get(steamid) or []
        if not queue:
            return 0
        state = self._achievement_state(steamid)
        library = self.db.get_snapshot(steamid, "library")
        game_names = {a: e[0] for a, e in (library[0].get("games") or {}).items()} if library else {}
        calls = 0
        while queue and calls < max_calls:
            appid = queue.pop(0)
            calls += 1
            try:
                result = fetch_achievements(self.client, steamid, appid)
            except SteamAPIError:
                queue.insert(0, appid)  # retry on the next cycle
                self.db.put_snapshot(steamid, "achievements", state, now)
                raise
            key = str(appid)
            seen_before = key in state
            if result is None:
                state[key] = {"checked": now, "unlocked": 0, "total": 0}
                continue
            unlocked, total = result
            known = self.db.activity_refs(steamid, "achievement", f"{appid}:")
            fresh = [u for u in unlocked if f"{appid}:{u[0]}" not in known]
            self.db.add_activity_points(steamid, "achievement", [(f"{appid}:{api}", ts) for api, ts, _ in unlocked])
            if seen_before and fresh:
                game = game_names.get(key, f"App {appid}")
                if len(fresh) == 1:
                    text = f"Unlocked “{fresh[0][2]}” in {game}"
                else:
                    text = f"Unlocked {len(fresh)} achievements in {game}"
                self._event(DeepEvent(steamid, "achievements", text, data={"appid": appid, "count": len(fresh)}), now)
            state[key] = {"checked": now, "unlocked": len(unlocked), "total": total}
        self.db.put_snapshot(steamid, "achievements", state, now)
        return calls


def _ban_changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    changes = []
    if new["vac_count"] > old.get("vac_count", 0):
        changes.append(f"VAC ban recorded (total {new['vac_count']})")
    elif old.get("vac") and not new["vac"]:
        changes.append("VAC ban no longer listed")
    if new["game_bans"] > old.get("game_bans", 0):
        changes.append(f"Game ban recorded (total {new['game_bans']})")
    if new["community"] != old.get("community", False):
        changes.append("Community ban" if new["community"] else "Community ban lifted")
    if new["economy"] != old.get("economy", "none"):
        changes.append(f"Trade status: {old.get('economy', 'none')} → {new['economy']}")
    return changes


def _minutes(minutes: int) -> str:
    hours, mins = divmod(int(minutes), 60)
    return f"{hours}h {mins:02d}m" if hours else f"{mins}m"

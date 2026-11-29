"""Tracking engine.

Every poll fetches all targets in one GetPlayerSummaries call and turns differences
into history:

* presence intervals  - (state, game, client) runs; gaps in polling (sleep, network
                        loss, restarts) are never bridged, so analysis knows exactly
                        when the tracker was watching
* status events       - persona state transitions
* game sessions       - start/stop with duration (restart-safe, partial sessions flagged)
* profile changes     - name, avatar, country, visibility, ...

Between polls it runs background work: ban checks, deep refresh (level, friends,
library, achievements) and timezone re-estimation, one small step at a time so the
poll cadence stays steady.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import fmt
from .analysis.activity import online_seconds
from .analysis.timezone import TimezoneEstimate, estimate_timezone
from .collectors import DeepCollector, DeepEvent, bans_clean
from .config import AlertRule, TrackerConfig
from .database import Database
from .lock import InstanceLock, TrackerLocked
from .models import CLIENT_LABELS, WATCHED_FIELDS, PersonaState, Player, profile_diff
from .notifiers import Notification, NotificationManager
from .steam_api import InvalidAPIKey, SteamAPIError, SteamClient

logger = logging.getLogger(__name__)

TZ_REFRESH_SECONDS = 15 * 60
TZ_HISTORY_DAYS = 120

# event kind -> notify_events key
_NOTIFY_KEYS = {
    "status": "status",
    "play": "game",
    "stop": "game",
    "profile": "profile",
    "bans": "bans",
    "level": "level",
    "friends": "friends",
    "library": "library",
    "achievements": "achievements",
    "alert": "alert",
}
_COLORS = {
    "status": 0x57CBDE,
    "play": 0x90BA3C,
    "stop": 0x8F98A0,
    "profile": 0x66C0F4,
    "bans": 0xE5534B,
    "level": 0xC9A64B,
    "friends": 0x66C0F4,
    "library": 0x66C0F4,
    "achievements": 0xC9A64B,
    "alert": 0xF1C40F,
}
_TITLES = {
    "status": "Status changed",
    "play": "Started playing",
    "stop": "Stopped playing",
    "profile": "Profile changed",
    "bans": "Ban status changed",
    "level": "Level up",
    "friends": "Friends changed",
    "library": "Library changed",
    "achievements": "Achievement unlocked",
    "alert": "Alert",
}


@dataclass
class TrackerEvent:
    kind: str
    steamid: str | None
    name: str
    text: str
    at: float
    level: str = "info"  # info | notice | warn | error
    data: dict[str, Any] = field(default_factory=dict)
    seq: int = 0  # monotonically increasing id (assigned on emit)


@dataclass
class TargetView:
    """Immutable snapshot of one target for rendering."""

    steamid: str
    name: str
    found: bool
    seen: bool
    public: bool
    state: PersonaState | None
    game: str | None
    client: str | None
    since: float | None
    since_exact: bool
    today_online: float
    last_online: float | None
    last_seen: float | None
    country: str | None
    tz: TimezoneEstimate | None
    level: int | None
    banned: bool
    avatar: str | None = None

    @property
    def sort_key(self) -> tuple:
        if not self.found or not self.seen:
            rank = 9
        elif not self.public:
            rank = 8
        elif self.game:
            rank = 0
        elif self.state in (PersonaState.ONLINE, PersonaState.LOOKING_TO_PLAY, PersonaState.LOOKING_TO_TRADE):
            rank = 1
        elif self.state is PersonaState.BUSY:
            rank = 2
        elif self.state in (PersonaState.AWAY, PersonaState.SNOOZE):
            rank = 3
        else:
            rank = 5
        return (rank, self.name.lower())


@dataclass
class EngineStatus:
    started_at: float
    polls: int = 0
    last_poll_at: float | None = None
    last_poll_seconds: float | None = None
    next_poll_at: float | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    fatal: str | None = None
    deep_runs: int = 0


@dataclass
class _Target:
    steamid: str
    index: int
    player: Player | None = None
    found: bool = True
    known_before: bool = False
    last_seen: float | None = None
    last_online: float | None = None
    state_since: float | None = None
    state_since_exact: bool = False
    presence_id: int | None = None
    presence_key: tuple | None = None
    session_id: int | None = None
    session_key: str | None = None
    session_started: float | None = None
    session_exact: bool = False
    today_online: float = 0.0
    next_deep_at: float = 0.0
    tz: TimezoneEstimate | None = None
    tz_at: float = 0.0
    level: int | None = None
    bans: dict[str, Any] | None = None
    missing_reported: bool = False


class Tracker:
    def __init__(
        self,
        config: TrackerConfig,
        db: Database,
        client: SteamClient,
        *,
        notifier: NotificationManager | None = None,
        clock: Callable[[], float] = time.time,
        estimate_iterations: int = 80,
    ) -> None:
        self.config = config
        self.db = db
        self.client = client
        self.notifier = notifier
        self.clock = clock
        self.estimate_iterations = estimate_iterations
        self.gap_limit = max(3 * config.poll_interval, 180)
        self.events: deque[TrackerEvent] = deque(maxlen=500)
        self.status = EngineStatus(started_at=clock())
        self._lock = threading.RLock()
        self._listeners: list[Callable[[TrackerEvent], None]] = []
        self._targets: dict[str, _Target] = {}
        self._bans_next_at = 0.0
        self._tz_cursor = 0
        self._seq = 0
        self._stop: threading.Event | None = None
        self.collector = DeepCollector(
            client, db, achievement_games=config.collect.achievement_games, emit=self._on_deep_event
        )
        self._started = False

    # ------------------------------------------------------------------ #
    # Events
    # ------------------------------------------------------------------ #
    def add_listener(self, listener: Callable[[TrackerEvent], None]) -> None:
        self._listeners.append(listener)

    def _emit(self, event: TrackerEvent) -> None:
        with self._lock:
            self._seq += 1
            event.seq = self._seq
            self.events.append(event)
        if event.steamid:
            logger.info("%s %s: %s", event.kind.upper(), event.name, event.text)
        else:
            logger.info("%s %s", event.kind.upper(), event.text)
        for listener in self._listeners:
            try:
                listener(event)
            except Exception:  # noqa: BLE001
                logger.exception("Event listener failed")
        self._notify(event)

    def _notify(self, event: TrackerEvent) -> None:
        if not self.notifier or not self.notifier.enabled:
            return
        key = _NOTIFY_KEYS.get(event.kind)
        if key is None or key not in self.config.notify_events:
            return
        if event.kind == "status" and event.data.get("old") and event.data.get("new"):
            return  # Online <-> Away <-> Snooze churn is noise; only notify on/offline
        target = self._targets.get(event.steamid or "")
        player = target.player if target else None
        fields = [(k, str(v)) for k, v in (event.data.get("fields") or [])]
        self.notifier.dispatch(
            Notification(
                title=_TITLES.get(event.kind, event.kind.title()),
                description=event.text,
                subject=event.name or None,
                color=_COLORS.get(event.kind, 0x66C0F4),
                thumbnail_url=player.avatar_url if player else None,
                fields=fields,
                url=player.profile_url if player else None,
            )
        )

    def _on_deep_event(self, event: DeepEvent, at: float) -> None:
        target = self._targets.get(event.steamid)
        name = target.player.name if target and target.player else event.steamid
        self._emit(TrackerEvent(event.kind, event.steamid, name, event.text, at, level=event.level, data=event.data))

    # ------------------------------------------------------------------ #
    # Startup
    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self._started:
            return
        now = self.clock()
        targets = list(self.config.target_users)
        self.db.close_open_presence_except(targets)
        with self._lock:
            for index, sid in enumerate(targets):
                self._targets[sid] = self._load_target(sid, index, now)
        self._refresh_today(now)
        self._started = True
        self._emit(
            TrackerEvent(
                "started",
                None,
                "",
                f"Tracking {len(targets)} profile{'s' if len(targets) != 1 else ''} · poll every {self.config.poll_interval}s",
                now,
            )
        )

    def _load_target(self, sid: str, index: int, now: float) -> _Target:
        t = _Target(steamid=sid, index=index)
        stored = self.db.get_profile(sid)
        if stored:
            data, updated = stored
            t.player = Player.from_api(data)
            t.last_seen = updated
            t.known_before = True
        row = self.db.open_presence_row(sid)
        if row:
            t.presence_id, t.presence_key = row.id, row.key
        session = self.db.open_session_row(sid)
        if session:
            t.session_id = session.id
            t.session_key = session.game_id or session.game_name
            t.session_started = session.started_at
            t.session_exact = session.start_observed
        t.last_online = self.db.last_online_at(sid)
        last_status = self.db.last_status_event(sid)
        if last_status and t.player and last_status[1] == int(t.player.state):
            t.state_since, t.state_since_exact = last_status[2], True
        level = self.db.get_snapshot(sid, "level")
        t.level = level[0].get("level") if level else None
        bans = self.db.get_snapshot(sid, "bans")
        t.bans = bans[0] if bans else None
        interval = self.config.deep_refresh_minutes * 60
        if interval:
            library = self.db.get_snapshot(sid, "library")
            last_deep = library[1] if library else 0.0
            t.next_deep_at = max(now + 3 + index * 4, last_deep + interval)
            if self.config.collect.achievements:
                self.collector.resume_queue(sid)
        return t

    def set_targets(self, steamids: list[str]) -> None:
        """Hot add/remove tracked profiles while running."""
        self.start()
        now = self.clock()
        wanted = list(dict.fromkeys(steamids))
        with self._lock:
            for sid in [s for s in self._targets if s not in wanted]:
                t = self._targets.pop(sid)
                end = t.last_seen or now
                with self.db.transaction():
                    if t.presence_id is not None:
                        self.db.close_presence(t.presence_id, end)
                    if t.session_id is not None:
                        self.db.close_session(t.session_id, end)
                self.collector.queues.pop(sid, None)
            for index, sid in enumerate(wanted):
                if sid not in self._targets:
                    self._targets[sid] = self._load_target(sid, index, now)
            self._targets = {sid: self._targets[sid] for sid in wanted}
        self.config.target_users = wanted

    def update_config(self, config: TrackerConfig, notifier: NotificationManager | None = None) -> None:
        """Apply new settings without restarting (the API key change needs a new Tracker)."""
        self.config = config
        self.gap_limit = max(3 * config.poll_interval, 180)
        self.collector.achievement_games = config.collect.achievement_games
        if notifier is not None:
            old, self.notifier = self.notifier, notifier
            if old is not None and old is not notifier:
                old.close()
        self.set_targets(list(config.target_users))

    # ------------------------------------------------------------------ #
    # Polling
    # ------------------------------------------------------------------ #
    def poll(self) -> bool:
        """One presence poll for every target. Returns False on a (recoverable) API failure."""
        self.start()
        started = self.clock()
        with self._lock:
            ids = list(self._targets)
        try:
            players = self.client.player_summaries(ids)
        except InvalidAPIKey:
            raise
        except SteamAPIError as exc:
            self.status.consecutive_failures += 1
            self.status.last_error = str(exc)
            self.db.log_fetch_error(len(ids), str(exc), started)
            if self.status.consecutive_failures == 1:
                self._emit(TrackerEvent("error", None, "", f"Steam API unavailable: {exc}", started, level="error"))
            return False

        now = self.clock()
        for sid in ids:
            target = self._targets.get(sid)
            if target is None:  # removed while the request was in flight
                continue
            data = players.get(sid)
            if data is None:
                target.found = False
                if not target.missing_reported:
                    target.missing_reported = True
                    self._emit(
                        TrackerEvent("error", sid, sid, "Profile not returned by Steam (deleted or invalid ID)", now, level="warn")
                    )
                continue
            target.found = True
            target.missing_reported = False
            backup = dict(vars(target))
            try:
                with self._lock, self.db.transaction():
                    pending = self._process(target, Player.from_api(data), now)
            except Exception:  # noqa: BLE001 - one bad profile must not stop tracking
                vars(target).update(backup)  # the transaction rolled back; keep memory in sync
                logger.exception("Failed to process %s", sid)
                continue
            for event in pending:
                self._emit(event)

        self._refresh_today(now)
        if self.status.consecutive_failures:
            self._emit(TrackerEvent("info", None, "", "Steam API reachable again", now))
        self.status.consecutive_failures = 0
        self.status.last_error = None
        self.status.polls += 1
        self.status.last_poll_at = now
        self.status.last_poll_seconds = self.clock() - started
        return True

    def _process(self, t: _Target, p: Player, now: float) -> list[TrackerEvent]:
        events: list[TrackerEvent] = []
        sid, name = t.steamid, p.name
        prev = t.player
        continuous = prev is not None and t.last_seen is not None and now - t.last_seen <= self.gap_limit
        resume_at = now if continuous else (t.last_seen or now)

        if prev is None:
            events.append(TrackerEvent("new", sid, name, "Now tracking this profile", now))
        elif self.config.track_profile_changes:
            changes = profile_diff(prev, p)
            if changes:
                self.db.insert_profile_changes(sid, changes, now)
                for field_name, (old, new) in changes.items():
                    events.append(
                        TrackerEvent(
                            "profile",
                            sid,
                            name,
                            describe_change(field_name, old, new),
                            now,
                            level="notice",
                            data={"field": field_name, "old": old, "new": new},
                        )
                    )

        prev_public = prev is not None and prev.is_public
        state = p.state
        new_since, new_exact = t.state_since, t.state_since_exact

        if not p.is_public:
            # Presence is hidden for non-public profiles (always reported as Offline).
            if t.presence_id is not None:
                self.db.close_presence(t.presence_id, resume_at)
            if t.session_id is not None:
                self.db.close_session(t.session_id, resume_at)
            t.presence_id = t.presence_key = None
            t.session_id = t.session_key = t.session_started = None
            new_since, new_exact = None, False
        else:
            # Emission order reads naturally: stop -> status -> play.
            stop_events: list[TrackerEvent] = []
            status_events: list[TrackerEvent] = []
            play_events: list[TrackerEvent] = []

            # -- status ------------------------------------------------------
            if continuous and prev_public and prev.state != state:  # type: ignore[union-attr]
                self.db.insert_status_event(sid, int(prev.state), int(state), now)  # type: ignore[union-attr]
                text = f"{prev.state.label} → {state.label}"  # type: ignore[union-attr]
                status_events.append(
                    TrackerEvent("status", sid, name, text, now, data={"old": int(prev.state), "new": int(state)})  # type: ignore[union-attr]
                )
                status_events.extend(
                    self._alerts("status", p, now, old_state=int(prev.state), new_state=int(state))  # type: ignore[union-attr]
                )
                new_since, new_exact = now, True
            elif not (continuous and prev_public and new_since is not None):
                new_since, new_exact = now, False

            # -- game session ------------------------------------------------
            game_key = p.game_key
            prev_game = prev.game_key if prev_public else None  # type: ignore[union-attr]
            continues = continuous and t.session_id is not None and t.session_key == game_key and game_key
            if not continues:
                if t.session_id is not None:
                    closed = self.db.close_session(t.session_id, resume_at)
                    if continuous and closed:
                        stop_events.append(
                            TrackerEvent(
                                "stop",
                                sid,
                                name,
                                f"{closed.game_name} · {fmt.duration(closed.duration)}",
                                now,
                                data={
                                    "game": closed.game_name,
                                    "duration": closed.duration,
                                    "fields": [("Duration", fmt.duration(closed.duration))],
                                },
                            )
                        )
                    t.session_id = t.session_key = t.session_started = None
                if game_key is not None:
                    observed = bool(continuous and prev_public and prev_game != game_key)
                    t.session_id = self.db.open_session(sid, p.game_name or "Unknown", p.game_id, now, observed)
                    t.session_key, t.session_started, t.session_exact = game_key, now, observed
                    if observed:
                        play_events.append(TrackerEvent("play", sid, name, p.game_name or "a game", now, data={"game": p.game_name}))
                        play_events.extend(self._alerts("game", p, now, game=p.game_name))
            events.extend(stop_events + status_events + play_events)

            # -- presence interval -------------------------------------------
            key = p.presence_key
            if t.presence_id is not None and continuous and t.presence_key == key:
                self.db.touch_presence(t.presence_id, now)
            else:
                if t.presence_id is not None:
                    self.db.close_presence(t.presence_id, resume_at)
                t.presence_id = self.db.open_presence(
                    sid, int(state), p.game_id, p.game_name if p.in_game else None, p.client, now
                )
                t.presence_key = key
            if state.is_online:
                t.last_online = now

        self.db.upsert_profile(sid, p.raw, now)
        t.player = p
        t.last_seen = now
        t.state_since, t.state_since_exact = new_since, new_exact
        return events

    # ------------------------------------------------------------------ #
    # Alerts
    # ------------------------------------------------------------------ #
    def _alerts(self, kind: str, p: Player, now: float, **payload: Any) -> list[TrackerEvent]:
        out = []
        local_hour = fmt.to_display(now).hour
        for rule in self.config.alert_rules:
            if rule.enabled and rule_matches(rule, kind, {"steamid": p.steamid, "personaname": p.name, **payload}, local_hour):
                out.append(TrackerEvent("alert", p.steamid, p.name, f"Rule “{rule.name}” matched", now, level="notice"))
        return out

    # ------------------------------------------------------------------ #
    # Background work
    # ------------------------------------------------------------------ #
    def background(self, deadline: float) -> None:
        """Run deep collection / estimation steps until `deadline` (clock time)."""
        try:
            self._background(deadline)
        except InvalidAPIKey:
            raise
        except SteamAPIError as exc:
            logger.warning("Background refresh failed: %s", exc)
        except Exception:  # noqa: BLE001
            logger.exception("Background task crashed")

    def _stopping(self) -> bool:
        return self._stop is not None and self._stop.is_set()

    def _background(self, deadline: float) -> None:
        now = self.clock()
        collect = self.config.collect
        interval = self.config.deep_refresh_minutes * 60
        with self._lock:
            targets = dict(self._targets)
        public = [sid for sid, t in targets.items() if t.found and t.player is not None]

        if interval and collect.bans and now >= self._bans_next_at and public:
            self._bans_next_at = now + interval
            for sid, bans in self.collector.refresh_bans(public, now).items():
                if sid in targets:
                    targets[sid].bans = bans

        if interval and not self._stopping():
            due = [t for t in targets.values() if t.found and t.player and t.next_deep_at <= now]
            if due and self.clock() < deadline:
                t = min(due, key=lambda x: x.next_deep_at)
                t.next_deep_at = now + interval
                self._deep_refresh(t, now)

            if collect.achievements:
                for sid in list(self.collector.queues):
                    if self.clock() >= deadline or self._stopping():
                        break
                    if sid in targets and self.collector.queues.get(sid):
                        self.collector.process_achievements(sid, self.clock(), max_calls=5)

        # timezone estimates: every target that has none yet (while time allows), then one per cycle
        if targets and self.clock() < deadline and not self._stopping():
            fresh = [t for t in targets.values() if not t.tz_at]
            for t in fresh:
                if self.clock() >= deadline or self._stopping():
                    break
                t.tz = self.estimate(t.steamid, iterations=self.estimate_iterations)
                t.tz_at = now
            if not fresh:
                ordered = list(targets.values())
                t = ordered[self._tz_cursor % len(ordered)]
                self._tz_cursor += 1
                if now - t.tz_at >= TZ_REFRESH_SECONDS:
                    t.tz = self.estimate(t.steamid, iterations=self.estimate_iterations)
                    t.tz_at = now

    def _deep_refresh(self, t: _Target, now: float) -> None:
        collect = self.config.collect
        sid = t.steamid
        try:
            if collect.level:
                level = self.collector.refresh_level(sid, now)
                if level:
                    t.level = level["level"]
            if collect.friends:
                self.collector.refresh_friends(sid, now)
            if collect.library:
                self.collector.refresh_library(sid, now)
            self.status.deep_runs += 1
        except SteamAPIError as exc:
            if isinstance(exc, InvalidAPIKey):
                raise
            t.next_deep_at = now + 300
            logger.warning("Deep refresh for %s failed: %s", sid, exc)

    def estimate(self, steamid: str, iterations: int = 200) -> TimezoneEstimate:
        now = self.clock()
        rows = self.db.presence(steamid, since=now - TZ_HISTORY_DAYS * 86400)
        points: dict[str, list[float]] = {"achievements": [], "last_played": []}
        for source, at in self.db.activity_points(steamid):
            key = "achievements" if source == "achievement" else source
            points.setdefault(key, []).append(at)
        target = self._targets.get(steamid)
        country = target.player.country if target and target.player else None
        return estimate_timezone(rows, points, country=country, iterations=iterations)

    def _refresh_today(self, now: float) -> None:
        start = fmt.day_start(now)
        with self._lock:
            targets = list(self._targets.values())
        for t in targets:
            t.today_online = online_seconds(self.db.presence(t.steamid, since=start), start, now)

    # ------------------------------------------------------------------ #
    # Main loop
    # ------------------------------------------------------------------ #
    def run(self, stop: threading.Event, sleep: Callable[[float], None] = time.sleep) -> None:
        lock = InstanceLock.for_database(getattr(self.db, "path", ""))
        if lock is not None and not lock.acquire():
            pid = lock.holder()
            raise TrackerLocked(
                "Another Steam Tracker is already tracking with this database"
                + (f" (process {pid})." if pid else ".")
            )
        try:
            self._run(stop, sleep)
        finally:
            if lock is not None:
                lock.release()

    def _run(self, stop: threading.Event, sleep: Callable[[float], None]) -> None:
        self._stop = stop
        self.start()
        while not stop.is_set():
            interval = self.config.poll_interval  # re-read: settings can change while running
            cycle_start = self.clock()
            try:
                ok = self.poll()
            except InvalidAPIKey as exc:
                self.status.fatal = str(exc)
                self._emit(TrackerEvent("error", None, "", str(exc), self.clock(), level="error"))
                raise
            except Exception as exc:  # noqa: BLE001 - keep a long-running tracker alive
                logger.exception("Poll cycle failed")
                self.status.consecutive_failures += 1
                self.status.last_error = f"{exc.__class__.__name__}: {exc}"
                if self.status.consecutive_failures == 1:
                    self._emit(TrackerEvent("error", None, "", f"Poll failed: {self.status.last_error}", self.clock(), level="error"))
                ok = False
            if ok:
                self.background(deadline=cycle_start + interval * 0.6)
                delay = interval
            else:
                delay = min(300.0, interval * 2 ** min(4, self.status.consecutive_failures))
            self.status.next_poll_at = cycle_start + delay
            while not stop.is_set():
                remaining = self.status.next_poll_at - self.clock()
                if remaining <= 0:
                    break
                sleep(min(0.25, remaining))

    # ------------------------------------------------------------------ #
    # Views
    # ------------------------------------------------------------------ #
    def views(self) -> list[TargetView]:
        with self._lock:
            out = []
            for t in self._targets.values():
                p = t.player
                public = bool(p and p.is_public)
                in_game = bool(p and public and p.in_game)
                since = t.session_started if in_game and t.session_started else t.state_since
                exact = t.session_exact if in_game and t.session_started else t.state_since_exact
                out.append(
                    TargetView(
                        steamid=t.steamid,
                        name=p.name if p else t.steamid,
                        found=t.found,
                        seen=p is not None,
                        public=public,
                        state=p.state if p and public else None,
                        game=p.game_name if in_game and p else None,
                        client=p.client if p and public else None,
                        since=since if public else None,
                        since_exact=exact,
                        today_online=t.today_online,
                        last_online=t.last_online or (p.last_logoff if p else None),
                        last_seen=t.last_seen,
                        country=p.country if p else None,
                        tz=t.tz,
                        level=t.level,
                        banned=bool(t.bans) and not bans_clean(t.bans),
                        avatar=p.avatar_url if p else None,
                    )
                )
            return sorted(out, key=lambda v: v.sort_key)

    def recent_events(self, limit: int = 20, after_seq: int = 0) -> list[TrackerEvent]:
        with self._lock:
            events = [e for e in self.events if e.seq > after_seq]
        return events[-limit:][::-1]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def describe_change(field_name: str, old: Any, new: Any) -> str:
    label = WATCHED_FIELDS.get(field_name, field_name)
    if field_name == "avatar":
        return "Changed avatar"
    if old in (None, "") and new not in (None, ""):
        return f"{label} set to “{new}”"
    if new in (None, "") and old not in (None, ""):
        return f"{label} removed (was “{old}”)"
    return f"{label}: “{old}” → “{new}”"


def rule_matches(rule: AlertRule, event_kind: str, payload: dict[str, Any], local_hour: int) -> bool:
    m = rule.match
    if "event_kind" in m and m["event_kind"] != event_kind:
        return False
    if "steamid" in m and str(m["steamid"]) != payload.get("steamid"):
        return False
    if "personaname" in m and str(m["personaname"]).lower() != str(payload.get("personaname", "")).lower():
        return False
    if "game" in m:
        if str(m["game"]).lower() not in str(payload.get("game") or "").lower():
            return False
    if "new_state" in m and int(m["new_state"]) != payload.get("new_state"):
        return False
    if "old_state" in m and int(m["old_state"]) != payload.get("old_state"):
        return False
    if "between_hours" in m:
        try:
            start, end = (int(x) for x in m["between_hours"])
        except (TypeError, ValueError):
            return False
        inside = start <= local_hour < end if start <= end else (local_hour >= start or local_hour < end)
        if not inside:
            return False
    return True


def client_label(client: str | None) -> str:
    return CLIENT_LABELS.get(client or "", "-")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)

"""Application state behind the web GUI: configuration, database and the tracker thread."""
from __future__ import annotations

import logging
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import fmt
from ..analysis.hidden import HiddenPlay
from ..analysis.timezone import TimezoneEstimate
from ..config import TrackerConfig
from ..database import Database
from ..engine import TZ_HISTORY_DAYS, Tracker, TrackerEvent
from ..evidence import LOOKBACK, detect_hidden, gather
from ..lock import TrackerLocked
from ..notifiers import NotificationManager
from ..steam_api import InvalidAPIKey, SteamClient
from ..timeline import build_timeline
from .serialize import db_views, event_to_json, view_to_json

logger = logging.getLogger(__name__)


class EngineController:
    """Runs the Tracker in a background thread; survives restarts with one continuous event feed."""

    def __init__(self, app: WebApp) -> None:
        self.app = app
        self._lock = threading.RLock()
        self.tracker: Tracker | None = None
        self.thread: threading.Thread | None = None
        self.stop_event: threading.Event | None = None
        self.client: SteamClient | None = None
        self.state = "stopped"  # stopped | running | error
        self.error_code: str | None = None
        self.error: str | None = None
        self.feed: deque[dict[str, Any]] = deque(maxlen=400)
        self.seq = 0
        self.user_stopped = False  # the user pressed "stop": don't auto-start on config changes

    # ------------------------------------------------------------------ #
    def _push(self, item: TrackerEvent | Any, *, history: bool = False, name: str | None = None) -> None:
        with self._lock:
            self.seq += 1
            self.feed.append(event_to_json(self.seq, item, name=name, history=history))

    def _on_event(self, event: TrackerEvent) -> None:
        if event.kind in ("started",):
            return
        self._push(event)

    def preload_history(self, limit: int = 40) -> None:
        names = {sid: str(d.get("personaname") or sid) for sid, (d, _u) in self.app.db.all_profiles().items()}
        for item in reversed(build_timeline(self.app.db, None, limit=limit)):
            self._push(item, history=True, name=names.get(item.steamid, item.steamid))

    # ------------------------------------------------------------------ #
    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> tuple[bool, str | None]:
        with self._lock:
            if self.running:
                return True, None
            config = self.app.config
            if not config.api_key:
                self.state, self.error_code, self.error = "stopped", "no_key", None
                return False, "no_key"
            if not config.target_users:
                self.state, self.error_code, self.error = "stopped", "no_targets", None
                return False, "no_targets"
            client = self.app.client_factory(config.api_key)
            db = Database(config.db_path).connect()
            notifier = NotificationManager(config.notifiers)
            tracker = Tracker(config, db, client, notifier=notifier)
            tracker.add_listener(self._on_event)
            stop = threading.Event()
            thread = threading.Thread(
                target=self._run, args=(tracker, stop, client, db), name="steam-tracker", daemon=True
            )
            self.tracker, self.stop_event, self.thread, self.client = tracker, stop, thread, client
            self.state, self.error_code, self.error = "running", None, None
            thread.start()
            return True, None

    def _run(self, tracker: Tracker, stop: threading.Event, client: SteamClient, db: Database) -> None:
        try:
            tracker.run(stop)
            with self._lock:
                if self.tracker is tracker and self.state == "running":
                    self.state = "stopped"
        except InvalidAPIKey as exc:
            with self._lock:
                self.state, self.error_code, self.error = "error", "invalid_key", str(exc)
        except TrackerLocked as exc:
            with self._lock:
                self.state, self.error_code, self.error = "error", "locked", str(exc)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Tracker thread crashed")
            with self._lock:
                self.state, self.error_code, self.error = "error", "crash", f"{exc.__class__.__name__}: {exc}"
        finally:
            if tracker.notifier is not None:
                tracker.notifier.close()
            client.close()
            db.close()

    def stop(self, timeout: float = 30.0) -> bool:
        with self._lock:
            stop, thread = self.stop_event, self.thread
        if stop is not None:
            stop.set()
        if thread is not None:
            thread.join(timeout)
            if thread.is_alive():
                return False
        with self._lock:
            self.tracker = self.thread = self.stop_event = self.client = None
            if self.state == "running":
                self.state = "stopped"
        return True

    def restart(self) -> tuple[bool, str | None]:
        if not self.stop():
            return False, "busy"
        return self.start()

    def apply_config(self, old: TrackerConfig, new: TrackerConfig) -> None:
        if not self.running:
            if new.autostart and new.api_key and new.target_users and not self.user_stopped:
                self.start()
            return
        if old.api_key != new.api_key:
            self.restart()
            return
        tracker = self.tracker
        if tracker is None:
            return
        notifier = None
        if [n.model_dump() for n in old.notifiers] != [n.model_dump() for n in new.notifiers]:
            notifier = NotificationManager(new.notifiers)
        tracker.update_config(new, notifier=notifier)
        if not new.target_users:
            self.stop()

    # ------------------------------------------------------------------ #
    def snapshot(self, after_seq: int = 0) -> dict[str, Any]:
        with self._lock:
            tracker = self.tracker
            events = [e for e in self.feed if e["seq"] > after_seq][-60:]
            state, code, error, seq = self.state, self.error_code, self.error, self.seq
        status: dict[str, Any] = {"state": state, "error_code": code, "error": error, "seq": seq}
        if tracker is not None:
            st = tracker.status
            status.update(
                polls=st.polls,
                last_poll_at=st.last_poll_at,
                last_poll_seconds=st.last_poll_seconds,
                next_poll_at=st.next_poll_at,
                failures=st.consecutive_failures,
                last_error=st.last_error,
                api_calls_today=tracker.client.stats.requests_today,
                poll_interval=tracker.config.poll_interval,
            )
            views = [view_to_json(v, v.avatar) for v in tracker.views()]
        else:
            views = db_views(
                self.app.db, list(self.app.config.target_users), tz_for=self.app.timezone_for, hidden_for=self.app.hidden_today
            )
        return {"status": status, "profiles": views, "events": events[::-1]}


ClientFactory = Callable[..., SteamClient]


class WebApp:
    def __init__(self, config_path: Path, *, client_factory: ClientFactory | None = None) -> None:
        # The factory exists so tests and demos can run the whole GUI against a fake Steam.
        self.client_factory: ClientFactory = client_factory or SteamClient
        self.config_path = Path(config_path).expanduser().resolve()
        self.config_exists = self.config_path.exists()
        if self.config_exists:
            self.config = TrackerConfig.load(self.config_path)
        else:
            self.config = TrackerConfig()
            self.config._path = self.config_path
            self.config._apply_env()
        try:
            fmt.set_display_timezone(self.config.display_timezone)
        except ValueError:
            fmt.set_display_timezone("local")
        self.lock = threading.RLock()
        self.db = Database(self.config.db_path).connect()
        self.engine = EngineController(self)
        self.token = secrets.token_urlsafe(24)
        self.started_at = time.time()
        self._cache: dict[tuple, tuple[float, Any]] = {}
        self.engine.preload_history()

    # ------------------------------------------------------------------ #
    def cache_get(self, key: tuple, ttl: float) -> Any:
        with self.lock:
            hit = self._cache.get(key)
            if hit and time.time() - hit[0] < ttl:
                return hit[1]
        return None

    def cache_put(self, key: tuple, value: Any) -> None:
        with self.lock:
            if len(self._cache) > 200:
                self._cache.clear()
            self._cache[key] = (time.time(), value)

    def cache_clear(self, steamid: str | None = None) -> None:
        with self.lock:
            if steamid is None:
                self._cache.clear()
            else:
                for key in [k for k in self._cache if steamid in k]:
                    del self._cache[key]

    # ------------------------------------------------------------------ #
    def save_config(self, new: TrackerConfig) -> None:
        with self.lock:
            old = self.config
            new._path = self.config_path
            new._key_from_env = old.key_from_env and new.api_key == old.api_key
            new.save(self.config_path)
            self.config_exists = True
            self.config = new
            try:
                fmt.set_display_timezone(new.display_timezone)
            except ValueError:
                fmt.set_display_timezone("local")
            self._cache.clear()
        self.engine.apply_config(old, new)

    def timezone_for(self, steamid: str, country: str | None, region: str | None = None) -> TimezoneEstimate | None:
        """Timezone estimate from stored data, cached for 15 minutes (used while tracking is off)."""
        key = ("tz", steamid, country, region)
        cached = self.cache_get(key, ttl=900)
        if cached is not None:
            return cached or None
        now = time.time()
        ev = gather(
            self.db, steamid, since=now - TZ_HISTORY_DAYS * 86400, until=now, country=country, region=region, gaps=False
        )
        estimate = ev.estimate(iterations=60) if ev.rows or ev.points else None
        self.cache_put(key, estimate or False)
        return estimate

    def hidden_today(self, steamid: str) -> tuple[float, dict[str, Any] | None, list[HiddenPlay]]:
        """Seconds played today while appearing offline, the latest such play, and the plays
        since yesterday (cached)."""
        key = ("hidden", steamid)
        cached = self.cache_get(key, ttl=300)
        if cached is not None:
            return cached
        now = time.time()
        start = fmt.day_start(now)
        rows = self.db.presence(steamid, since=start - 86400 - LOOKBACK)
        hidden = detect_hidden(self.db, steamid, rows, start - 86400)
        today = sum(max(0.0, min(h.end, now) - max(h.start, start)) for h in hidden)
        last = max(hidden, key=lambda h: h.end) if hidden else None
        value = (today, {"game": last.game, "start": last.start, "end": last.end, "strong": last.strong} if last else None, hidden)
        self.cache_put(key, value)
        return value

    def client(self) -> SteamClient | None:
        return self.client_factory(self.config.api_key) if self.config.api_key else None

    def close(self) -> None:
        self.engine.stop(timeout=15)
        self.db.close()

"""Local web server for the GUI (Python standard library only).

Security model
--------------
* Binds to 127.0.0.1 by default. Requests whose Host header is not a loopback name
  are refused, which defeats DNS-rebinding attacks.
* State-changing requests must be JSON and carry `X-Requested-With: steam-tracker`;
  browsers cannot add that header cross-origin without a CORS preflight, which this
  server never grants, so other websites cannot drive the API (CSRF).
* When bound to a non-loopback address, every API call also needs the session token
  printed at start-up (cookie or `X-Token` header).
* Secrets (API key, webhook URLs, bot tokens) are never sent back in full.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import mimetypes
import os
import re
import socket
import sys
import threading
import time
import webbrowser
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..analysis import geo
from ..analysis.activity import (
    daily_series,
    daily_windows,
    hour_grid,
    summarize_presence,
    summarize_sessions,
    typical_day,
)
from ..config import EVENT_KINDS, TrackerConfig
from ..database import Database
from ..evidence import Social, gather
from ..models import Player
from ..notifiers import Notification, build_notifier
from ..report import build_report, resolve_steamid
from ..steam_api import InvalidAPIKey, SteamAPIError, SteamClient, TargetNotFound
from ..timeline import TIMELINE_KINDS, build_timeline
from .app import WebApp
from .serialize import _event_data, report_to_json

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
MAX_BODY = 1_000_000
SAMPLE_STEAMID = "76561197960287930"
MASK = "•"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.status = status
        self.code = code
        self.message = message or code


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, str]
    body: Any
    params: dict[str, str] = field(default_factory=dict)

    def arg(self, name: str, default: str | None = None) -> str | None:
        return self.query.get(name, default)

    def int_arg(self, name: str, default: int, lo: int, hi: int) -> int:
        try:
            return max(lo, min(hi, int(self.query.get(name, default))))
        except (TypeError, ValueError):
            return default

    @property
    def lang(self) -> str:
        lang = (self.query.get("lang") or "en").lower()
        return lang if lang in ("en", "tr") else "en"


@dataclass
class RawResponse:
    body: bytes
    content_type: str
    filename: str | None = None


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def mask_secret(value: str | None, keep: int = 4) -> str | None:
    if not value:
        return None
    return MASK * 12 + value[-keep:] if len(value) > keep else MASK * 8


def is_masked(value: Any) -> bool:
    return isinstance(value, str) and MASK in value


def _since(value: str | None) -> float | None:
    if not value:
        return None
    match = re.fullmatch(r"(\d+)\s*([mhdw])", value.strip().lower())
    if not match:
        raise ApiError(400, "bad_request", "since must look like 30m, 24h, 7d or 2w")
    return time.time() - int(match.group(1)) * {"m": 60, "h": 3600, "d": 86400, "w": 604800}[match.group(2)]


def _client_or_error(app: WebApp) -> SteamClient:
    client = app.client()
    if client is None:
        raise ApiError(400, "no_key", "Add your Steam Web API key in Settings first.")
    return client


def _names(db: Database) -> dict[str, str]:
    return {sid: str(d.get("personaname") or sid) for sid, (d, _u) in db.all_profiles().items()}


# --------------------------------------------------------------------------- #
# API handlers
# --------------------------------------------------------------------------- #
def api_meta(app: WebApp, req: Request) -> dict[str, Any]:
    c = app.config
    return {
        "version": __version__,
        "setup_required": not c.api_key,
        "has_key": bool(c.api_key),
        "key_source": ("env" if c.key_from_env else "file") if c.api_key else None,
        "targets": len(c.target_users),
        "language": c.language,
        "display_timezone": c.display_timezone,
        "show_games": c.show_games,
        "engine": app.engine.state,
        "config_path": str(app.config_path),
        "config_exists": app.config_exists,
        "tz_database": geo.tz_database_available(),
    }


def api_state(app: WebApp, req: Request) -> dict[str, Any]:
    after = req.int_arg("after", 0, 0, 10**12)
    snap = app.engine.snapshot(after)
    snap["now"] = time.time()
    snap["setup_required"] = not app.config.api_key
    return snap


def _report(app: WebApp, steamid: str, req: Request, *, live: bool) -> dict[str, Any]:
    lang = req.lang
    days = req.int_arg("days", 120, 1, 3650)
    games = req.int_arg("games", 20, 0, 200)
    key = (steamid, lang, days, "live" if live else "db")
    if not live:
        cached = app.cache_get(key, ttl=60)
        if cached is not None:
            return cached
    client = _client_or_error(app) if live else None
    try:
        data = build_report(
            steamid,
            config=app.config,
            db=app.db,
            client=client,
            deep_games=games if live else 0,
            days=days,
        )
    finally:
        if client:
            client.close()
    payload = report_to_json(data, lang)
    app.cache_put((steamid, lang, days, "db"), payload)
    return payload


def api_profile(app: WebApp, req: Request) -> dict[str, Any]:
    steamid = req.params["sid"]
    if steamid not in app.config.target_users and app.db.get_profile(steamid) is None:
        raise ApiError(404, "not_found", "This profile has no stored data. Use Lookup instead.")
    return _report(app, steamid, req, live=False)


def api_profile_refresh(app: WebApp, req: Request) -> dict[str, Any]:
    if isinstance(req.body, dict) and "games" in req.body:
        req.query["games"] = str(req.body["games"])
    return _report(app, req.params["sid"], req, live=True)


def api_lookup(app: WebApp, req: Request) -> dict[str, Any]:
    query = (req.arg("q") or "").strip()
    if not query:
        raise ApiError(400, "bad_request", "Enter a profile URL, custom name or SteamID.")
    client = _client_or_error(app)
    try:
        steamid = resolve_steamid(query, client, app.db)
    finally:
        client.close()
    cached = app.cache_get((steamid, req.lang, "lookup"), ttl=300)
    if cached is not None:
        return cached
    payload = _report(app, steamid, req, live=True)
    app.cache_put((steamid, req.lang, "lookup"), payload)
    return payload


def api_add_targets(app: WebApp, req: Request) -> dict[str, Any]:
    body = req.body if isinstance(req.body, dict) else {}
    raw = body.get("targets") or ([body["target"]] if body.get("target") else [])
    if isinstance(raw, str):
        raw = [raw]
    entries = [str(x).strip() for x in raw if str(x).strip()][:50]
    if not entries:
        raise ApiError(400, "bad_request", "Nothing to add.")
    client = _client_or_error(app)
    results: list[dict[str, Any]] = []
    try:
        resolved: list[tuple[str, str | None, str | None]] = []
        for text in entries:
            try:
                resolved.append((text, resolve_steamid(text, client), None))
            except TargetNotFound as exc:
                resolved.append((text, None, str(exc)))
        ids = [sid for _t, sid, _e in resolved if sid]
        summaries = client.player_summaries(ids) if ids else {}
    finally:
        client.close()

    config = app.config.model_copy(deep=True)
    changed = False
    for text, sid, error in resolved:
        if sid is None:
            results.append({"input": text, "status": "not_found", "message": error})
            continue
        if sid not in summaries:
            results.append({"input": text, "steamid": sid, "status": "not_found"})
            continue
        player = Player.from_api(summaries[sid])
        entry = {"input": text, "steamid": sid, "name": player.name, "avatar": player.avatar_url, "public": player.is_public}
        if sid in config.target_users:
            entry["status"] = "exists"
        else:
            config.target_users.append(sid)
            entry["status"] = "added"
            changed = True
        results.append(entry)
    if changed:
        app.save_config(config)  # starts tracking when autostart is on and the user hasn't stopped it
    return {"results": results, "targets": app.config.target_users}


def api_remove_target(app: WebApp, req: Request) -> dict[str, Any]:
    sid = req.params["sid"]
    purge = req.arg("purge") in ("1", "true", "yes")
    config = app.config.model_copy(deep=True)
    if sid in config.target_users:
        config.target_users.remove(sid)
        app.save_config(config)
    if purge:
        app.db.purge(sid)
        app.cache_clear()
    return {"removed": sid, "purged": purge, "targets": app.config.target_users}


def api_history(app: WebApp, req: Request) -> dict[str, Any]:
    steamid = req.arg("steamid") or None
    kinds = {k for k in (req.arg("kinds") or "").split(",") if k in TIMELINE_KINDS} or None
    limit = req.int_arg("limit", 100, 1, 2000)
    items = build_timeline(app.db, steamid, limit=limit, kinds=kinds, since=_since(req.arg("since")))
    names = _names(app.db)
    return {
        "items": [
            {
                "at": i.at,
                "kind": i.kind,
                "steamid": i.steamid or None,
                "name": names.get(i.steamid, i.steamid),
                "text": i.text,
                "data": _event_data(i),
            }
            for i in items
        ]
    }


def api_compare(app: WebApp, req: Request) -> dict[str, Any]:
    days = req.int_arg("days", 30, 1, 3650)
    now = time.time()
    since = now - days * 86400
    from .. import fmt

    viewer_offset = fmt.display_offset_hours(now)
    rows_out = []
    for sid in app.config.target_users:
        stored = app.db.get_profile(sid)
        player = Player.from_api(stored[0]) if stored else None
        ev = gather(
            app.db, sid, since=since, until=now,
            country=player.country if player else None, region=player.region if player else None,
        )
        rows = ev.rows
        tz = ev.estimate(iterations=60)
        # days and "usually online" on their estimated clock when there is one (as on the profile
        # page), else the viewer's; the hourly rhythm below is always in the viewer's time
        theirs = bool(tz.usable and tz.local_offset is not None)
        usual_offset = tz.local_offset if theirs and tz.local_offset is not None else viewer_offset
        a = summarize_presence(rows, offset_hours=usual_offset)
        s = summarize_sessions(app.db.sessions(sid, since=since), now=now, last_seen=stored[1] if stored else None)
        grid = hour_grid(rows, offset_hours=viewer_offset)
        series = daily_series(rows, viewer_offset)[-days:]
        usual = typical_day(daily_windows(rows, usual_offset)) if rows else None
        rows_out.append(
            {
                "steamid": sid,
                "name": player.name if player else sid,
                "avatar": player.avatar_url if player else None,
                "observed_days": round(a.days, 1),
                "online_per_day": round(a.per_day(a.online)),
                "active_days": a.active_days,
                "observed_full_days": a.observed_days,
                "usual": None
                if usual is None
                else {"first": round(usual.first, 2), "last": round(usual.last, 2), "theirs": theirs, "offset": usual_offset},
                "in_game_per_day": round(a.per_day(a.in_game)),
                "sessions": s.count,
                "median_session": round(s.median) if s.complete else None,
                "top_game": a.games[0][0] if a.games else (s.per_game[0][0] if s.per_game else None),
                "tz": {"label": tz.label, "offset": tz.local_offset, "confidence": tz.confidence}
                if tz.local_offset is not None
                else None,
                "last_online": max((r.ended_at for r in rows if r.state != 0), default=None),
                "hourly": [None if v is None else round(v, 4) for v in grid.hourly("online")],
                "daily": [{"date": d.date, "online": round(d.online / 3600, 2)} for d in series],
                "hidden_total": round(ev.hidden_seconds),
                "untracked_total": round(ev.untracked_seconds),
            }
        )
    return {
        "days": days,
        "viewer_offset": viewer_offset,
        "rows": rows_out,
        "pairs": together_pairs(app.db, list(app.config.target_users), since),
    }


def together_pairs(db: Database, targets: list[str], since: float) -> list[dict[str, Any]]:
    """Every pair of tracked profiles that played together, most time first."""
    social = Social.load(db, targets, since)
    out = []
    for i, sid in enumerate(targets):
        for partner in social.partners(sid, among=targets[i + 1 :]):
            item = partner.to_dict()
            item.pop("spans", None)
            out.append({"a": sid, "b": partner.steamid, **item})
    return sorted(out, key=lambda x: (x["confirmed_seconds"] > 0, x["seconds"]), reverse=True)


# -- settings ---------------------------------------------------------------- #
_SECRET_FIELDS = {"discord": ("webhook_url",), "telegram": ("bot_token",), "webhook": ("url",)}


def settings_json(app: WebApp) -> dict[str, Any]:
    c = app.config
    notifiers = []
    for n in c.notifiers:
        data = n.model_dump()
        for name in _SECRET_FIELDS.get(data["type"], ()):
            data[name] = mask_secret(data.get(name), keep=6)
        if data["type"] == "webhook":
            data["headers"] = {k: mask_secret(v, keep=2) for k, v in (data.get("headers") or {}).items()}
        notifiers.append(data)
    return {
        "api_key": {
            "set": bool(c.api_key),
            "masked": mask_secret(c.api_key),
            "source": ("env" if c.key_from_env else "file") if c.api_key else None,
        },
        "target_users": c.target_users,
        "poll_interval": c.poll_interval,
        "deep_refresh_minutes": c.deep_refresh_minutes,
        "collect": c.collect.model_dump(),
        "display_timezone": c.display_timezone,
        "language": c.language,
        "show_games": c.show_games,
        "notifiers": notifiers,
        "notify_events": c.notify_events,
        "event_kinds": list(EVENT_KINDS),
        "alert_rules": [r.model_dump() for r in c.alert_rules],
        "track_profile_changes": c.track_profile_changes,
        "autostart": c.autostart,
        "open_browser": c.open_browser,
        "web_host": c.web_host,
        "web_port": c.web_port,
        "database_path": str(c.db_path),
        "database_setting": c.database_path,
        "config_path": str(app.config_path),
        "log_level": c.log_level,
        "tz_database": geo.tz_database_available(),
    }


EDITABLE = (
    "poll_interval",
    "deep_refresh_minutes",
    "collect",
    "display_timezone",
    "language",
    "show_games",
    "notifiers",
    "notify_events",
    "alert_rules",
    "track_profile_changes",
    "autostart",
    "open_browser",
    "web_host",
    "web_port",
    "log_level",
    "database_path",
)


def api_get_settings(app: WebApp, req: Request) -> dict[str, Any]:
    return settings_json(app)


def api_put_settings(app: WebApp, req: Request) -> dict[str, Any]:
    body = req.body if isinstance(req.body, dict) else {}
    current = app.config.model_dump(mode="json")
    old_notifiers = current.get("notifiers", [])
    for key in EDITABLE:
        if key in body:
            current[key] = body[key]
    # masked secrets mean "keep the stored value"
    for i, n in enumerate(current.get("notifiers") or []):
        if not isinstance(n, dict):
            continue
        previous = old_notifiers[i] if i < len(old_notifiers) and old_notifiers[i].get("type") == n.get("type") else {}
        for name in _SECRET_FIELDS.get(n.get("type", ""), ()):
            if is_masked(n.get(name)) or (not n.get(name) and previous.get(name)):
                n[name] = previous.get(name, "")
        if n.get("type") == "webhook":
            headers = n.get("headers") or {}
            old_headers = previous.get("headers") or {}
            n["headers"] = {k: (old_headers.get(k, "") if is_masked(v) else v) for k, v in headers.items()}
    if "display_timezone" in body:
        from .. import fmt

        try:
            fmt.parse_timezone(str(body["display_timezone"]))  # validated here, applied by save_config
        except ValueError as exc:
            raise ApiError(400, "invalid_settings", str(exc)) from exc
    try:
        new = TrackerConfig.model_validate(current)
    except ValueError as exc:
        raise ApiError(400, "invalid_settings", str(exc)) from exc
    new.api_key = app.config.api_key
    app.save_config(new)
    return settings_json(app)


def api_set_key(app: WebApp, req: Request) -> dict[str, Any]:
    body = req.body if isinstance(req.body, dict) else {}
    key = str(body.get("api_key") or "").strip()
    if not re.fullmatch(r"[0-9A-Fa-f]{32}", key):
        raise ApiError(400, "invalid_key_format", "A Steam Web API key is 32 hexadecimal characters.")
    verified = True
    try:
        with app.client_factory(key, max_retries=1) as client:
            client.player_summaries([SAMPLE_STEAMID])
    except InvalidAPIKey as exc:
        raise ApiError(400, "invalid_key", "Steam rejected this key.") from exc
    except SteamAPIError:
        verified = False  # offline: save anyway
    config = app.config.model_copy(deep=True)
    config.api_key = key
    app.save_config(config)
    return {"ok": True, "verified": verified, "settings": settings_json(app)}


def api_delete_key(app: WebApp, req: Request) -> dict[str, Any]:
    config = app.config.model_copy(deep=True)
    config.api_key = None
    app.engine.stop()
    app.save_config(config)
    return settings_json(app)


def api_test_notifier(app: WebApp, req: Request) -> dict[str, Any]:
    body = req.body if isinstance(req.body, dict) else {}
    index = body.get("index")
    if not isinstance(index, int) or not 0 <= index < len(app.config.notifiers):
        raise ApiError(400, "bad_request", "Save the notification channel first.")
    notifier = build_notifier(app.config.notifiers[index])
    import requests

    try:
        with requests.Session() as session:
            status = notifier.send(
                session,
                Notification(
                    title="Steam Tracker test",
                    description="Notifications are working.",
                    subject="Steam Tracker",
                ),
            )
    except requests.RequestException as exc:
        raise ApiError(502, "notify_failed", f"Could not reach the service: {exc.__class__.__name__}") from exc
    if status >= 400:
        raise ApiError(502, "notify_failed", f"The service answered HTTP {status}.")
    return {"ok": True, "status": status}


def api_engine_start(app: WebApp, req: Request) -> dict[str, Any]:
    ok, code = app.engine.start()
    if not ok:
        raise ApiError(400, code or "cannot_start", code or "cannot start")
    app.engine.user_stopped = False
    return {"state": app.engine.state}


def api_engine_stop(app: WebApp, req: Request) -> dict[str, Any]:
    if not app.engine.stop():
        raise ApiError(409, "busy", "The tracker is still finishing a request.")
    app.engine.user_stopped = True
    return {"state": app.engine.state}


EXPORT_TABLES = {
    "presence": "SELECT * FROM presence",
    "game_sessions": "SELECT * FROM game_sessions",
    "status_events": "SELECT * FROM status_events",
    "profile_history": "SELECT * FROM profile_history",
    "events": "SELECT * FROM events",
    "playtime_log": "SELECT * FROM playtime_log",
    "activity_points": "SELECT * FROM activity_points",
    "library_checks": "SELECT * FROM library_checks",
    "lobby_sightings": "SELECT * FROM lobby_sightings",
    "profiles": "SELECT steamid, updated_at, snapshot_json FROM profiles",
}


def api_export(app: WebApp, req: Request) -> RawResponse:
    fmt_ = req.arg("format", "csv")
    steamid = req.arg("steamid") or None
    tables: dict[str, list[dict[str, Any]]] = {}
    for name, sql in EXPORT_TABLES.items():
        params: tuple = ()
        if steamid:
            sql += " WHERE steamid = ?"
            params = (steamid,)
        tables[name] = [dict(r) for r in app.db._query(sql, params)]
    stamp = time.strftime("%Y%m%d-%H%M")
    if fmt_ == "json":
        body = json.dumps(tables, ensure_ascii=False, indent=1, default=str).encode("utf-8")
        return RawResponse(body, "application/json", f"steam_tracker_{stamp}.json")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, rows in tables.items():
            text = io.StringIO()
            if rows:
                writer = csv.DictWriter(text, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            archive.writestr(f"{name}.csv", text.getvalue())
    return RawResponse(buffer.getvalue(), "application/zip", f"steam_tracker_{stamp}.zip")


ROUTES: list[tuple[str, re.Pattern[str], Callable[[WebApp, Request], Any]]] = [
    ("GET", re.compile(r"^/api/meta$"), api_meta),
    ("GET", re.compile(r"^/api/state$"), api_state),
    ("GET", re.compile(r"^/api/profile/(?P<sid>\d{17})$"), api_profile),
    ("POST", re.compile(r"^/api/profile/(?P<sid>\d{17})/refresh$"), api_profile_refresh),
    ("GET", re.compile(r"^/api/lookup$"), api_lookup),
    ("POST", re.compile(r"^/api/targets$"), api_add_targets),
    ("DELETE", re.compile(r"^/api/targets/(?P<sid>\d{17})$"), api_remove_target),
    ("GET", re.compile(r"^/api/history$"), api_history),
    ("GET", re.compile(r"^/api/compare$"), api_compare),
    ("GET", re.compile(r"^/api/settings$"), api_get_settings),
    ("PUT", re.compile(r"^/api/settings$"), api_put_settings),
    ("POST", re.compile(r"^/api/settings/api-key$"), api_set_key),
    ("DELETE", re.compile(r"^/api/settings/api-key$"), api_delete_key),
    ("POST", re.compile(r"^/api/settings/test-notifier$"), api_test_notifier),
    ("POST", re.compile(r"^/api/engine/start$"), api_engine_start),
    ("POST", re.compile(r"^/api/engine/stop$"), api_engine_stop),
    ("GET", re.compile(r"^/api/export$"), api_export),
]


# --------------------------------------------------------------------------- #
# HTTP plumbing
# --------------------------------------------------------------------------- #
class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], app: WebApp, *, require_token: bool) -> None:
        super().__init__(address, Handler)
        self.app = app
        self.require_token = require_token


class Handler(BaseHTTPRequestHandler):
    server: Server
    server_version = f"SteamTracker/{__version__}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A002
        logger.debug("%s - %s", self.address_string(), fmt % args)

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    # ------------------------------------------------------------------ #
    def _host_allowed(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            name = host[1 : host.find("]")] if "]" in host else host
        else:
            name = host.rsplit(":", 1)[0] if ":" in host else host
        if name in LOOPBACK:
            return True
        bind = self.server.server_address[0]
        return self.server.require_token and name not in ("",) and (bind in ("0.0.0.0", "::") or name == bind)

    def _token_ok(self, query: dict[str, str]) -> bool:
        if not self.server.require_token:
            return True
        token = self.server.app.token
        if self.headers.get("X-Token") == token or query.get("token") == token:
            return True
        cookie = SimpleCookie(self.headers.get("Cookie") or "")
        return "st_token" in cookie and cookie["st_token"].value == token

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        parsed = urlparse(origin)
        host = (self.headers.get("Host") or "").lower()
        return parsed.netloc.lower() == host

    def _handle(self, method: str) -> None:
        url = urlparse(self.path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if not self._host_allowed():
                raise ApiError(403, "forbidden_host", "Unexpected Host header.")
            if url.path.startswith("/api/"):
                self._api(method, url.path, query)
            elif method == "GET":
                self._static(url.path, query)
            else:
                raise ApiError(405, "method_not_allowed")
        except ApiError as exc:
            self._json(exc.status, {"error": exc.code, "message": exc.message})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:  # noqa: BLE001
            logger.exception("Unhandled error for %s %s", method, self.path)
            try:
                self._json(500, {"error": "internal", "message": "Internal error - see the log file."})
            except OSError:
                pass

    def _api(self, method: str, path: str, query: dict[str, str]) -> None:
        if not self._token_ok(query):
            raise ApiError(401, "unauthorized", "Open the link printed in the terminal.")
        body: Any = None
        if method in ("POST", "PUT", "DELETE"):
            if self.headers.get("X-Requested-With") != "steam-tracker" or not self._origin_ok():
                raise ApiError(403, "csrf", "Cross-site request refused.")
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ApiError(413, "too_large")
            raw = self.rfile.read(length) if length else b""
            if raw:
                if "application/json" not in (self.headers.get("Content-Type") or ""):
                    raise ApiError(415, "json_required")
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ApiError(400, "bad_json") from exc
        for route_method, pattern, handler in ROUTES:
            match = pattern.match(path)
            if match and route_method == method:
                req = Request(method, path, query, body, match.groupdict())
                try:
                    result = handler(self.server.app, req)
                except InvalidAPIKey as exc:
                    raise ApiError(400, "invalid_key", str(exc)) from exc
                except TargetNotFound as exc:
                    raise ApiError(404, "not_found", str(exc)) from exc
                except SteamAPIError as exc:
                    raise ApiError(502, "steam_unavailable", str(exc)) from exc
                if isinstance(result, RawResponse):
                    self._raw(200, result)
                else:
                    self._json(200, result)
                return
        if any(pattern.match(path) for _m, pattern, _h in ROUTES):
            raise ApiError(405, "method_not_allowed")
        raise ApiError(404, "unknown_endpoint")

    def _static(self, path: str, query: dict[str, str]) -> None:
        if path in ("/", "/index.html"):
            file = STATIC_DIR / "index.html"
        else:
            rel = path.lstrip("/")
            if rel.startswith("static/"):
                rel = rel[len("static/") :]
            file = (STATIC_DIR / rel).resolve()
            if STATIC_DIR.resolve() not in file.parents or not file.is_file():
                raise ApiError(404, "not_found")
        body = file.read_bytes()
        ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        extra = {}
        if file.name == "index.html":
            body = body.replace(b"__VERSION__", __version__.encode())
            if self.server.require_token and query.get("token") == self.server.app.token:
                extra["Set-Cookie"] = f"st_token={self.server.app.token}; HttpOnly; SameSite=Strict; Path=/"
        self._send(200, body, ctype, cache="no-cache", extra=extra)

    # ------------------------------------------------------------------ #
    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str, allow_nan=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", cache="no-store")

    def _raw(self, status: int, response: RawResponse) -> None:
        extra = {}
        if response.filename:
            extra["Content-Disposition"] = f'attachment; filename="{response.filename}"'
        self._send(status, response.body, response.content_type, cache="no-store", extra=extra)

    def _send(self, status: int, body: bytes, ctype: str, *, cache: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


# --------------------------------------------------------------------------- #
def _free_port(host: str, preferred: int, attempts: int = 20) -> int:
    for port in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    raise OSError(f"No free port between {preferred} and {preferred + attempts - 1}")


def create_server(app: WebApp, host: str | None = None, port: int | None = None, *, token: bool | None = None) -> Server:
    host = host or app.config.web_host or "127.0.0.1"
    port = _free_port(host, port or app.config.web_port)
    require_token = token if token is not None else host not in LOOPBACK
    return Server((host, port), app, require_token=require_token)


def server_url(server: Server) -> str:
    host, port = server.server_address[:2]
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    if ":" in shown:
        shown = f"[{shown}]"
    url = f"http://{shown}:{port}/"
    if server.require_token:
        url += f"?token={server.app.token}"
    return url


def _has_desktop() -> bool:
    """Opening a browser on a headless Linux box could start a text browser in the terminal."""
    if sys.platform.startswith(("win", "darwin")):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001 - a missing browser must never stop the server
        logger.info("Could not open a browser for %s", url)


def serve(app: WebApp, server: Server, *, open_browser: bool = True) -> None:
    if app.config.autostart and app.config.api_key and app.config.target_users and not app.engine.user_stopped:
        app.engine.start()
    if open_browser and _has_desktop():
        threading.Timer(0.6, _open_browser, args=(server_url(server),)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()
        app.close()

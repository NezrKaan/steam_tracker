"""Command-line interface."""
from __future__ import annotations

import copy
import csv
import json
import logging
import logging.handlers
import os
import re
import signal
import sys
import threading
import time
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Any

import click
from rich.live import Live
from rich.text import Text

from . import __version__, fmt
from .analysis import geo
from .analysis.activity import summarize_presence, summarize_sessions
from .config import (
    API_KEY_ENV_VARS,
    DEFAULT_CONFIG_PATH,
    ConfigError,
    DiscordNotifierConfig,
    TelegramNotifierConfig,
    TrackerConfig,
)
from .database import SCHEMA_VERSION, Database, DatabaseError
from .engine import Tracker
from .lock import TrackerLocked
from .models import Player
from .notifiers import NotificationManager
from .report import build_report, resolve_steamid
from .steam_api import InvalidAPIKey, SteamAPIError, SteamClient, TargetNotFound
from .timeline import GAME_KINDS, TIMELINE_KINDS, build_timeline
from .ui.banner import banner
from .ui.dashboard import Dashboard, format_event_line
from .ui.report import render_report
from .ui.theme import (
    DASH,
    DOT,
    RING,
    make_console,
    state_label,
    state_style,
    tag_style,
    tag_text,
)
from .ui.widgets import PlainTable, simple_table

console = make_console()
err_console = make_console(stderr=True)

CONTEXT = {"help_option_names": ["-h", "--help"], "max_content_width": 100}
SAMPLE_STEAMID = "76561197960287930"  # Gabe Newell's public profile, used for key checks


# --------------------------------------------------------------------------- #
# Plumbing
# --------------------------------------------------------------------------- #
def config_option(fn: Callable) -> Callable:
    return click.option(
        "-c",
        "--config",
        "config_path",
        type=click.Path(path_type=Path, dir_okay=False),
        default=DEFAULT_CONFIG_PATH,
        envvar="STEAM_TRACKER_CONFIG",
        show_default=True,
        help="Path to config.json.",
    )(fn)


def fail(message: str, hint: str | None = None) -> None:
    err_console.print(Text.assemble(("Error: ", "bad"), message))
    if hint:
        err_console.print(Text(hint, style="muted"))
    raise SystemExit(1)


def handle_errors(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except InvalidAPIKey as exc:
            fail(str(exc), "Create or check your key at https://steamcommunity.com/dev/apikey")
        except TargetNotFound as exc:
            fail(str(exc), "Accepted: profile URL, custom URL name, SteamID64, STEAM_0:X:Y, [U:1:X] or friend code.")
        except ConfigError as exc:
            fail(str(exc))
        except DatabaseError as exc:
            fail(str(exc))
        except TrackerLocked as exc:
            fail(str(exc), "Stop the other instance (web GUI or `steam-tracker run`) first, or use another --config.")
        except SteamAPIError as exc:
            fail(str(exc), "Steam may be down or your connection is offline. Try again shortly.")

    return wrapper


def load_config(path: Path, *, required: bool = True) -> TrackerConfig:
    try:
        config = TrackerConfig.load(path)
    except FileNotFoundError:
        if required:
            fail(f"No config file at {path}.", "Run `steam-tracker init` first (or pass --config).")
        config = TrackerConfig()
        config._apply_env()
    _apply_display_tz(config)
    return config


def _apply_display_tz(config: TrackerConfig) -> None:
    try:
        fmt.set_display_timezone(config.display_timezone)
    except ValueError as exc:
        err_console.print(Text(f"Warning: {exc}. Using local time.", style="warn"))
        fmt.set_display_timezone("local")


def make_client(config: TrackerConfig, *, required: bool = True) -> SteamClient | None:
    if not config.api_key:
        if required:
            fail(
                "No Steam Web API key configured.",
                f"Add it with `steam-tracker init`, or set the {API_KEY_ENV_VARS[0]} environment variable.",
            )
        return None
    return SteamClient(config.api_key)


def open_db(config: TrackerConfig, *, must_exist: bool = False) -> Database | None:
    path = config.db_path
    if must_exist and not path.exists():
        return None
    return Database(path).connect()


def setup_logging(config: TrackerConfig, *, console_level: int | None = None) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(getattr(logging, config.log_level))
    try:
        config.log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            config.log_path, maxBytes=config.log_max_bytes, backupCount=config.log_backup_count, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
        root.addHandler(handler)
    except OSError as exc:
        err_console.print(Text(f"Warning: cannot write log file ({exc})", style="warn"))
    if console_level is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setLevel(console_level)
        stream.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        root.addHandler(stream)
    for noisy in ("urllib3", "requests"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _parse_since(value: str | None) -> float | None:
    if not value:
        return None
    match = re.fullmatch(r"(\d+)\s*([mhdw])", value.strip().lower())
    if not match:
        raise click.BadParameter("use a number with m, h, d or w (e.g. 30m, 24h, 7d)")
    amount, unit = int(match.group(1)), match.group(2)
    return time.time() - amount * {"m": 60, "h": 3600, "d": 86400, "w": 604800}[unit]


def _plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def _name_map(db: Database | None) -> dict[str, str]:
    if db is None:
        return {}
    return {sid: str(data.get("personaname") or sid) for sid, (data, _u) in db.all_profiles().items()}


# --------------------------------------------------------------------------- #
# Group
# --------------------------------------------------------------------------- #
@click.group(context_settings=CONTEXT, invoke_without_command=True)
@click.version_option(__version__, "-V", "--version", prog_name="steam-tracker")
@click.option("-c", "--config", "config_path", type=click.Path(path_type=Path, dir_okay=False), default=None,
              help="Config file for the web app and every command (same as STEAM_TRACKER_CONFIG).")
@click.pass_context
def cli(ctx: click.Context, config_path: Path | None) -> None:
    """Steam Tracker - presence monitoring and activity analysis for public Steam profiles.

    Run without a command to open the web app (all settings, charts and analysis).
    The commands below are the same features for the terminal.
    """
    if config_path is not None:
        # becomes the --config default of whichever subcommand runs
        ctx.default_map = {name: {"config_path": config_path} for name in cli.commands}
    if ctx.invoked_subcommand is None:
        env = os.environ.get("STEAM_TRACKER_CONFIG")
        ctx.invoke(web, config_path=config_path or Path(env or DEFAULT_CONFIG_PATH))


def _print_banner(subtitle: str) -> None:
    if console.size.width >= 68:
        console.print(banner(subtitle))
    else:
        console.print(Text.assemble(("STEAM TRACKER", "title"), (f"  {subtitle}", "muted")))


def _welcome() -> None:
    _print_banner(f"Presence monitoring & activity analysis for public Steam profiles · v{__version__}")
    console.print()
    grid = PlainTable.grid(padding=(0, 3))
    grid.add_column(style="accent", no_wrap=True)
    grid.add_column(style="muted")
    rows = [
        ("", "Open the web app (default)"),
        ("init", "Set up API key and options"),
        ("add <profile> …", "Track profiles (URL, name, SteamID, code)"),
        ("run", "Live dashboard (--headless for servers)"),
        ("report <profile>", "Activity, rhythm, timezone, games"),
        ("list", "Tracked profiles and last known state"),
        ("stats", "Compare tracked profiles"),
        ("history [profile]", "Event timeline"),
        ("export <dir>", "Export data to CSV or JSON"),
        ("doctor", "Check config, API key and database"),
    ]
    for cmd, desc in rows:
        grid.add_row(f"steam-tracker {cmd}".rstrip(), desc)
    console.print(grid)
    console.print(Text("\nRun steam-tracker <command> --help for details.", style="muted"))


# --------------------------------------------------------------------------- #
# web GUI (the default)
# --------------------------------------------------------------------------- #
@cli.command(short_help="Open the web app (default command).")
@config_option
@click.option("--host", help="Address to listen on (default from config: 127.0.0.1). 0.0.0.0 allows other devices.")
@click.option("--port", type=click.IntRange(0, 65535), help="Port (default from config: 8765; the next free one is used).")
@click.option("--no-browser", is_flag=True, help="Don't open a browser window.")
@click.option("--no-tracking", is_flag=True, help="Don't start tracking automatically.")
@handle_errors
def web(config_path: Path, host: str | None, port: int | None, no_browser: bool, no_tracking: bool) -> None:
    """Open the web app: dashboard, charts, analysis and every setting (including the API key).

    The server only listens on this computer unless you choose another --host; then every
    request needs the access token that is printed below (it's part of the link)."""
    from .web.app import WebApp
    from .web.server import create_server, serve, server_url

    app = WebApp(config_path)
    config = app.config
    setup_logging(config, console_level=logging.ERROR)
    if no_tracking:
        app.engine.user_stopped = True
    server = create_server(app, host, port)
    url = server_url(server)
    _print_banner(f"Web app · v{__version__}")
    lines = [
        Text.assemble(("  Open ", "muted"), (url, "accent")),
        Text.assemble(("  Config ", "muted"), str(app.config_path)),
    ]
    if not config.api_key:
        lines.append(Text("  First run: the page walks you through adding your Steam Web API key.", style="muted"))
    elif not config.target_users:
        lines.append(Text("  No profiles yet: add them on the Overview page.", style="muted"))
    else:
        state = "paused (--no-tracking)" if no_tracking or not config.autostart else "starts automatically"
        lines.append(Text(f"  Tracking {_plural(len(config.target_users), 'profile')}, {state}.", style="muted"))
    if server.require_token:
        lines.append(Text("  Reachable from other devices: the link above contains the access token.", style="warn"))
    lines.append(Text("  Ctrl+C stops the server and tracking. Terminal commands: steam-tracker --help", style="muted"))
    console.print()
    for line in lines:
        console.print(line)
    console.print()

    def _terminate(*_: Any) -> None:  # service managers send SIGTERM: shut down as cleanly as Ctrl+C
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _terminate)
    except (ValueError, AttributeError, OSError):
        pass
    started = time.time()
    try:
        serve(app, server, open_browser=config.open_browser and not no_browser)
    except KeyboardInterrupt:
        pass
    console.print(Text(f"Stopped after {fmt.duration(time.time() - started)}. Data is in {config.db_path}.", style="muted"))


# `steam-tracker gui` is accepted as an alias.
_gui = copy.copy(web)
_gui.hidden = True
cli.add_command(_gui, "gui")
cli.add_command(click.Command("help", callback=_welcome, hidden=True))


# --------------------------------------------------------------------------- #
# init
# --------------------------------------------------------------------------- #
@cli.command(short_help="Interactive first-time setup.")
@config_option
@click.option("-f", "--force", is_flag=True, help="Overwrite an existing config file.")
@handle_errors
def init(config_path: Path, force: bool) -> None:
    """Interactive first-time setup."""
    if config_path.exists() and not force:
        fail(f"{config_path} already exists.", "Use --force to overwrite it.")
    _print_banner(f"Setup · v{__version__}")
    console.print(Text("\nGet a free key at https://steamcommunity.com/dev/apikey (any domain name works).\n", style="muted"))

    env_key = next((os.environ[v].strip() for v in API_KEY_ENV_VARS if os.environ.get(v, "").strip()), None)
    store_key = True
    if env_key:
        console.print(Text(f"Using the API key from ${API_KEY_ENV_VARS[0]}.", style="ok"))
        key, store_key = env_key, False
    else:
        key = ""
        for _attempt in range(3):
            key = click.prompt("Steam Web API key", hide_input=True).strip()
            if _check_key(key) is not False:
                break
        else:
            fail("Could not validate the API key.")

    interval = click.prompt("Poll interval (seconds)", default=30, type=click.IntRange(10, 3600))
    notifiers: list = []
    if click.confirm("Send notifications to a Discord webhook?", default=False):
        notifiers.append(DiscordNotifierConfig(webhook_url=click.prompt("Discord webhook URL").strip()))
    if click.confirm("Send notifications to Telegram?", default=False):
        token = click.prompt("Telegram bot token", hide_input=True).strip()
        chat = click.prompt("Telegram chat id (@channel or numeric id)").strip()
        notifiers.append(TelegramNotifierConfig(bot_token=token, chat_id=chat))

    config = TrackerConfig(api_key=key if store_key else None, poll_interval=interval, notifiers=notifiers)
    config.save(config_path)
    console.print(Text.assemble(("\n✓ ", "ok"), f"Saved {config_path}"))
    if store_key:
        console.print(
            Text(
                f"The key is stored in {config_path.name}; keep that file private (never commit it).",
                style="muted",
            )
        )
    console.print(Text("\nNext: steam-tracker add <profile url>   then   steam-tracker run", style="accent"))


def _check_key(key: str) -> bool | None:
    """True = valid, False = rejected, None = could not check (offline)."""
    if len(key) < 20:
        console.print(Text("That does not look like a Steam Web API key (32 characters).", style="warn"))
        return False
    try:
        with console.status("Checking key with Steam…"):
            with SteamClient(key, max_retries=1) as client:
                client.player_summaries([SAMPLE_STEAMID])
    except InvalidAPIKey:
        console.print(Text("Steam rejected this key.", style="bad"))
        return False
    except SteamAPIError as exc:
        console.print(Text(f"Could not reach Steam to verify the key ({exc}); saving it anyway.", style="warn"))
        return None
    console.print(Text("✓ Key works", style="ok"))
    return True


# --------------------------------------------------------------------------- #
# add / remove / list
# --------------------------------------------------------------------------- #
@cli.command(short_help="Track one or more profiles.")
@click.argument("targets", nargs=-1, required=True)
@config_option
@handle_errors
def add(targets: tuple[str, ...], config_path: Path) -> None:
    """Track one or more profiles.

    TARGETS can be profile URLs, custom URL names, SteamID64s, STEAM_0:X:Y,
    [U:1:X] or friend codes.
    """
    config = load_config(config_path)
    client = make_client(config, required=False)
    table = simple_table("", "Input", "Profile", "SteamID64", "Result")
    resolved: list[tuple[str, str | None, str]] = []
    for raw in targets:
        try:
            sid = resolve_steamid(raw, client)
        except TargetNotFound as exc:
            resolved.append((raw, None, str(exc)))
            continue
        resolved.append((raw, sid, ""))

    names: dict[str, str] = {}
    ids = [sid for _r, sid, _e in resolved if sid]
    if client and ids:
        try:
            names = {sid: Player.from_api(d).name for sid, d in client.player_summaries(ids).items()}
        except SteamAPIError:
            names = {}

    changed = False
    for raw, sid, error in resolved:
        if sid is None:
            table.add_row(Text("✗", style="bad"), raw, Text(DASH, style="muted"), Text(DASH, style="muted"), Text(error, style="bad"))
            continue
        if client and names and sid not in names:
            table.add_row(Text("✗", style="bad"), raw, Text(DASH, style="muted"), sid, Text("no such profile", style="bad"))
            continue
        if sid in config.target_users:
            table.add_row(Text("•", style="muted"), raw, names.get(sid, DASH), sid, Text("already tracked", style="muted"))
            continue
        config.target_users.append(sid)
        changed = True
        table.add_row(Text("✓", style="ok"), raw, names.get(sid, DASH), sid, Text("added", style="ok"))
    console.print(table)
    if changed:
        config.save()
        console.print(Text(f"Tracking {_plural(len(config.target_users), 'profile')}. Start with: steam-tracker run", style="muted"))


@cli.command(short_help="Stop tracking profiles.")
@click.argument("targets", nargs=-1, required=True)
@config_option
@click.option("--purge", is_flag=True, help="Also delete all stored history for these profiles.")
@handle_errors
def remove(targets: tuple[str, ...], config_path: Path, purge: bool) -> None:
    """Stop tracking profiles (by SteamID, URL, custom name or stored name)."""
    config = load_config(config_path)
    db = open_db(config, must_exist=True)
    client = make_client(config, required=False)
    removed: list[str] = []
    for raw in targets:
        try:
            sid = resolve_steamid(raw, client, db)
        except TargetNotFound as exc:
            console.print(Text.assemble(("✗ ", "bad"), f"{raw}: {exc}"))
            continue
        if sid not in config.target_users:
            console.print(Text.assemble(("• ", "muted"), f"{raw} ({sid}) is not tracked"))
            continue
        config.target_users.remove(sid)
        removed.append(sid)
        console.print(Text.assemble(("✓ ", "ok"), f"Removed {raw} ({sid})"))
    if removed:
        config.save()
    if purge and removed and db is not None:
        if click.confirm(f"Permanently delete stored history for {len(removed)} profile(s)?", default=False):
            for sid in removed:
                db.purge(sid)
            console.print(Text("History deleted.", style="muted"))
    if db:
        db.close()


@cli.command("list", short_help="Tracked profiles and last known state.")
@config_option
@handle_errors
def list_targets(config_path: Path) -> None:
    """Tracked profiles with their last known state."""
    config = load_config(config_path)
    if not config.target_users:
        console.print(Text("No profiles tracked yet. Add one with: steam-tracker add <profile>", style="muted"))
        return
    db = open_db(config)
    assert db is not None
    now = time.time()
    wide = console.size.width >= 100
    table = simple_table(expand=True)
    table.add_column("  Profile", no_wrap=True, overflow="ellipsis", ratio=2, min_width=12)
    table.add_column("Status", no_wrap=True, min_width=8)
    table.add_column("Game", no_wrap=True, overflow="ellipsis", ratio=2)
    table.add_column("Last seen", no_wrap=True)
    table.add_column("Tracked", no_wrap=True, justify="right")
    if wide:
        table.add_column("Country", no_wrap=True)
    table.add_column("SteamID64", no_wrap=True, min_width=17, style="muted")
    for sid in config.target_users:
        stored = db.get_profile(sid)
        if not stored:
            cells = [Text(f"{RING} {DASH}", style="muted"), Text("not seen yet", style="muted"), DASH, DASH, DASH]
            cells += ([DASH] if wide else []) + [sid]
            table.add_row(*cells)
            continue
        p, updated = Player.from_api(stored[0]), stored[1]
        stale = now - updated > 600
        if not p.is_public:
            dot, status, game = Text(RING, style="muted"), Text("Private", style="muted"), Text(DASH, style="muted")
        else:
            style = state_style(p.state, p.in_game) if not stale else "muted"
            dot = Text(DOT if p.state.is_online and not stale else RING, style=style)
            status = Text(state_label(p.state, p.in_game), style=style)
            game = Text(p.game_name or DASH, style="" if p.in_game else "muted")
        bounds = db.presence_bounds(sid)
        tracked = fmt.duration(bounds[1] - bounds[0], short=True) if bounds else DASH
        cells = [Text.assemble(dot, " ", p.name), status, game, fmt.ago(updated, now), tracked]
        if wide:
            cells.append(p.country or DASH)
        cells.append(sid)
        table.add_row(*cells)
    console.print(table)
    console.print(Text("Status is as of the last poll; start `steam-tracker run` for live data.", style="muted"))
    db.close()


# --------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------- #
@cli.command(short_help="Start tracking (live dashboard).")
@config_option
@click.option("--headless", is_flag=True, help="No dashboard; print events as log lines (for servers/services).")
@click.option("--interval", type=click.IntRange(10, 3600), help="Override the poll interval (seconds).")
@click.option("--inline", is_flag=True, help="Draw the dashboard inline instead of full screen.")
@handle_errors
def run(config_path: Path, headless: bool, interval: int | None, inline: bool) -> None:
    """Start tracking (live dashboard by default)."""
    config = load_config(config_path)
    if interval:
        config.poll_interval = interval
    if not config.target_users:
        fail("No profiles to track.", "Add one first: steam-tracker add <profile url>")
    client = make_client(config)
    assert client is not None
    db = open_db(config)
    assert db is not None
    notifier = NotificationManager(config.notifiers)
    tracker = Tracker(config, db, client, notifier=notifier)
    stop = threading.Event()
    setup_logging(config, console_level=logging.WARNING if headless else None)

    def _terminate(*_: Any) -> None:
        stop.set()

    try:
        signal.signal(signal.SIGTERM, _terminate)
    except (ValueError, AttributeError, OSError):
        pass

    started = time.time()
    try:
        if headless:
            _print_banner(
                f"v{__version__} · {_plural(len(config.target_users), 'profile')} · poll every "
                f"{config.poll_interval}s · {config.db_path}"
            )
            tracker.add_listener(lambda event: console.print(format_event_line(event)))
            tracker.run(stop)
        else:
            dashboard = Dashboard(tracker, console, db_size=db.size_bytes)
            with Live(
                console=console,
                get_renderable=dashboard.render,
                refresh_per_second=2,
                screen=not inline,
                transient=False,
                redirect_stdout=False,
                redirect_stderr=False,
            ):
                tracker.run(stop)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        notifier.close()
        client.close()
        db.close()
    elapsed = fmt.duration(time.time() - started)
    console.print(
        Text(
            f"Stopped after {elapsed} · {_plural(tracker.status.polls, 'poll')} · "
            f"{_plural(client.stats.requests, 'API call')} · "
            f"data saved to {config.db_path}",
            style="muted",
        )
    )


# --------------------------------------------------------------------------- #
# report / lookup
# --------------------------------------------------------------------------- #
@cli.command(short_help="Full analysis of one profile.")
@click.argument("target")
@config_option
@click.option("--games", default=20, show_default=True, type=click.IntRange(0, 300),
              help="Games to read achievement unlock times from (0 = skip, faster).")
@click.option("--days", default=120, show_default=True, type=click.IntRange(1, 3650),
              help="How much tracked history to analyse.")
@click.option("--offline", is_flag=True, help="Use stored data only (no API calls).")
@click.option("--game-details/--no-game-details", default=None,
              help="Include top games, game sessions, library and achievements (default: the show_games setting).")
@click.option("--json", "as_json", is_flag=True, help="Print the analysis as JSON.")
@handle_errors
def report(
    target: str, config_path: Path, games: int, days: int, offline: bool, game_details: bool | None, as_json: bool
) -> None:
    """Full analysis of one profile: daily activity, rhythm, timezone and evidence.

    Works for any public profile. Tracked profiles also use their recorded history.
    """
    config = load_config(config_path, required=False)
    db = open_db(config, must_exist=True)
    client = None if offline else make_client(config, required=db is None)
    try:
        steamid = resolve_steamid(target, client, db)
        if as_json:
            data = build_report(steamid, config=config, db=db, client=client, deep_games=games, days=days)
            click.echo(json.dumps(report_json(data), indent=2, ensure_ascii=False))
            return
        with console.status("Collecting data…", spinner="dots") as status:

            def progress(label: str, done: int, total: int) -> None:
                suffix = f" ({done + 1}/{total})" if total > 1 else ""
                status.update(Text(f"{label}{suffix}"))

            data = build_report(steamid, config=config, db=db, client=client, deep_games=games, days=days, progress=progress)
        show = config.show_games if game_details is None else game_details
        for block in render_report(data, console.size.width, games=show):
            console.print(block)
    finally:
        if client:
            client.close()
        if db:
            db.close()


lookup = copy.copy(report)
lookup.hidden = True
cli.add_command(lookup, "lookup")


def report_json(r) -> dict[str, Any]:
    tz = r.timezone
    p = r.player
    out: dict[str, Any] = {
        "steamid": r.steamid,
        "name": p.name if p else None,
        "tracked": r.tracked,
        "live": r.live,
        "profile": p.raw if p else None,
        "bans": r.bans,
        "level": r.level,
        "friends_count": len((r.friends or {}).get("friends", {})) if r.friends and not r.friends.get("private") else None,
        "library": None,
        "achievements": r.achievements or None,
        "activity": None,
        "sessions": None,
        "timezone": None,
    }
    if r.library_summary:
        lib = r.library_summary
        out["library"] = {
            "games": lib.count,
            "played": lib.played,
            "hours": round(lib.minutes / 60, 1),
            "hours_2weeks": round(lib.minutes_2weeks / 60, 1),
            "top": [{"appid": g.appid, "name": g.name, "hours": round(g.minutes / 60, 1)} for g in lib.top],
        }
    if r.activity:
        a = r.activity
        out["activity"] = {
            "observed_hours": round(a.observed / 3600, 1),
            "online_hours": round(a.online / 3600, 1),
            "in_game_hours": round(a.in_game / 3600, 1),
            "coverage": round(a.coverage, 3),
            "clients": {k: round(v / 3600, 2) for k, v in a.clients.items()},
            "top_games": [{"name": n, "hours": round(s / 3600, 2)} for n, s in a.games[:10]],
        }
    if r.sessions:
        s = r.sessions
        out["sessions"] = {"count": s.count, "median_minutes": round(s.median / 60, 1), "longest_minutes": round(s.longest / 60, 1)}
    if tz:
        out["timezone"] = {
            "estimate": tz.label if tz.local_offset is not None else None,
            "utc_offset": tz.local_offset,
            "activity_offset": tz.offset,
            "confidence": tz.confidence,
            "signal": tz.signal,
            "range": [tz.low, tz.high],
            "basis": tz.basis,
            "quiet_hours_utc": list(tz.quiet) if tz.quiet else None,
            "peak_hours_utc": list(tz.peak) if tz.peak else None,
            "country": tz.country,
            "country_match": tz.country_match,
            "same_clock_as": tz.regions,
            "sources": [
                {"source": s.key, "samples": s.samples, "best_offset": s.best, "stability": round(s.agreement, 3),
                 "used": s.usable, "note": s.reason}
                for s in tz.sources
            ],
            "notes": tz.notes,
        }
    return out


# --------------------------------------------------------------------------- #
# history / stats
# --------------------------------------------------------------------------- #
@cli.command(short_help="Event timeline.")
@click.argument("target", required=False)
@config_option
@click.option("-n", "--limit", default=40, show_default=True, type=click.IntRange(1, 10000))
@click.option("-k", "--kind", "kinds", multiple=True, type=click.Choice(TIMELINE_KINDS),
              help="Only these event kinds. Without it, level, library, playtime and achievement events "
              "are left out unless the show_games setting is on.")
@click.option("--since", help="Only events newer than this, e.g. 6h, 2d, 1w.")
@handle_errors
def history(target: str | None, config_path: Path, limit: int, kinds: tuple[str, ...], since: str | None) -> None:
    """Event timeline for one or all tracked profiles."""
    config = load_config(config_path)
    db = open_db(config, must_exist=True)
    if db is None:
        console.print(Text("No data recorded yet.", style="muted"))
        return
    steamid = resolve_steamid(target, make_client(config, required=False), db) if target else None
    wanted = set(kinds) or (None if config.show_games else set(TIMELINE_KINDS) - GAME_KINDS)
    items = build_timeline(db, steamid, limit=limit, kinds=wanted, since=_parse_since(since))
    names = _name_map(db)
    if not items:
        console.print(Text("No events found.", style="muted"))
        db.close()
        return
    table = simple_table("Time", "Event", "Profile", "Details")
    now = time.time()
    for item in items:
        table.add_row(
            Text(fmt.stamp(item.at, now), style="muted"),
            Text(tag_text(item.kind), style=tag_style(item.kind)),
            names.get(item.steamid, item.steamid),
            Text(item.text, style="muted" if item.kind == "playtime" else ""),
        )
    console.print(table)
    db.close()


@cli.command(short_help="Compare tracked profiles.")
@config_option
@click.option("--days", default=30, show_default=True, type=click.IntRange(1, 3650))
@click.option("--game-details/--no-game-details", default=None,
              help="Add in-game time, game sessions and top game (default: the show_games setting).")
@handle_errors
def stats(config_path: Path, days: int, game_details: bool | None) -> None:
    """Side-by-side summary of all tracked profiles."""
    config = load_config(config_path)
    games = config.show_games if game_details is None else game_details
    db = open_db(config, must_exist=True)
    if db is None or not config.target_users:
        console.print(Text("No data recorded yet.", style="muted"))
        return
    now = time.time()
    since = now - days * 86400
    # "Active days" also shows how much was tracked: its second number counts the days tracked 12+ hours
    headers = ["Profile", "Online per day", "Active days", "Usual hours", "While offline", "Timezone", "Last online"]
    if games:
        headers += ["In game per day", "Sessions", "Top game"]
    table = simple_table(*headers)
    # names, "09:30–01:00" and "UTC+3 (high)" stay whole; the other columns wrap to fit 80 columns
    for index in (0, 3, 5):
        table.columns[index].no_wrap = True
    table.columns[0].max_width = 18
    from .analysis.activity import daily_windows, typical_day
    from .evidence import gather

    with console.status("Analysing…"):
        for sid in config.target_users:
            stored = db.get_profile(sid)
            player = Player.from_api(stored[0]) if stored else None
            name = player.name if player else sid
            ev = gather(
                db, sid, since=since, until=now,
                country=player.country if player else None, region=player.region if player else None, gaps=False,
            )
            rows = ev.rows
            tz = ev.estimate(iterations=60)
            # days and "usual hours" on their estimated clock when there is one, else yours (as in `report`)
            offset = tz.local_offset if tz.usable and tz.local_offset is not None else fmt.display_offset_hours(now)
            a = summarize_presence(rows, offset_hours=offset)
            s = summarize_sessions(db.sessions(sid, since=since), now=now, last_seen=stored[1] if stored else None)
            top = a.games[0][0] if a.games else (s.per_game[0][0] if s.per_game else DASH)
            tz_text = Text(tz.label) if tz.local_offset is not None else Text(DASH, style="muted")
            if tz.local_offset is not None:
                tz_text.append(f" ({tz.confidence})", style="muted")
            last_online = max((r.ended_at for r in rows if r.state != 0), default=None)
            usual = typical_day(daily_windows(rows, offset)) if rows else None
            cells: list[Any] = [
                name,
                fmt.hours(a.per_day(a.online)) if a.observed else DASH,
                f"{a.active_days}/{a.observed_days}" if a.observed_days else DASH,
                f"{_clock(usual.first)}–{_clock(usual.last)}" if usual else Text(DASH, style="muted"),
                fmt.hours(ev.hidden_seconds) if ev.hidden else Text(DASH, style="muted"),
                tz_text,
                fmt.ago(last_online, now) if last_online else DASH,
            ]
            if games:
                cells += [
                    fmt.hours(a.per_day(a.in_game)) if a.observed else DASH,
                    str(s.count) if s.count else DASH,
                    Text(top, overflow="ellipsis"),
                ]
            table.add_row(*cells)
    console.print(table)
    console.print(
        Text(
            f"Last {days} days · Active days: 10+ min online, of days tracked 12+ h · Usual hours: median first "
            "and last time online, in their estimated time when there is a timezone estimate · While offline: "
            "played while appearing offline (from library playtime, included in Online per day).",
            style="muted",
        )
    )
    db.close()


def _clock(hour: float) -> str:
    minutes = int(round((hour % 24) * 60)) % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #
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


@cli.command(short_help="Export data to CSV or JSON.")
@click.argument("output", type=click.Path(path_type=Path, file_okay=False))
@config_option
@click.option("--format", "out_format", type=click.Choice(["csv", "json"]), default="csv", show_default=True)
@click.option("--target", help="Only this profile.")
@handle_errors
def export(output: Path, config_path: Path, out_format: str, target: str | None) -> None:
    """Export every table to CSV files (or one JSON file)."""
    config = load_config(config_path)
    db = open_db(config, must_exist=True)
    if db is None:
        fail("No database yet - nothing to export.")
    assert db is not None
    steamid = resolve_steamid(target, make_client(config, required=False), db) if target else None
    output.mkdir(parents=True, exist_ok=True)
    summary = simple_table("Table", "Rows", "File")
    bundle: dict[str, list[dict[str, Any]]] = {}
    for name, sql in EXPORT_TABLES.items():
        params: tuple = ()
        if steamid:
            sql += " WHERE steamid = ?"
            params = (steamid,)
        rows = [dict(r) for r in db.conn.execute(sql, params).fetchall()]
        if out_format == "csv":
            path = output / f"{name}.csv"
            with path.open("w", encoding="utf-8", newline="") as handle:
                if rows:
                    writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                    writer.writeheader()
                    writer.writerows(rows)
            summary.add_row(name, f"{len(rows):,}", str(path))
        else:
            bundle[name] = rows
            summary.add_row(name, f"{len(rows):,}", "")
    if out_format == "json":
        path = output / "steam_tracker_export.json"
        path.write_text(json.dumps(bundle, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        console.print(Text(f"Wrote {path}", style="ok"))
    console.print(summary)
    db.close()


# --------------------------------------------------------------------------- #
# doctor / misc
# --------------------------------------------------------------------------- #
@cli.command(short_help="Check config, API key, database.")
@config_option
def doctor(config_path: Path) -> None:
    """Check configuration, API key, database and terminal."""
    table = simple_table("", "Check", "Result")
    ok, warn, bad = Text("✓", style="ok"), Text("!", style="warn"), Text("✗", style="bad")

    def row(mark: Text, check: str, detail: str) -> None:
        table.add_row(mark, check, Text(detail, style="" if mark is ok else mark.style))

    row(ok if sys.version_info >= (3, 10) else bad, "Python", sys.version.split()[0])
    config: TrackerConfig | None = None
    try:
        config = TrackerConfig.load(config_path)
        row(ok, "Config", str(config.path))
    except FileNotFoundError:
        row(bad, "Config", f"{config_path} not found - run `steam-tracker init`")
    except ConfigError as exc:
        row(bad, "Config", str(exc).splitlines()[0])

    if config is not None:
        _apply_display_tz(config)
        if config.api_key:
            source = "environment" if config.key_from_env else "config file"
            try:
                with SteamClient(config.api_key, max_retries=1) as client:
                    started = time.monotonic()
                    client.player_summaries([SAMPLE_STEAMID])
                    row(ok, "API key", f"valid ({source}) · Steam answered in {time.monotonic() - started:.2f}s")
            except InvalidAPIKey:
                row(bad, "API key", f"rejected by Steam ({source})")
            except SteamAPIError as exc:
                row(warn, "API key", f"could not verify: {exc}")
        else:
            row(bad, "API key", f"missing - set {API_KEY_ENV_VARS[0]} or run init")
        row(ok if config.target_users else warn, "Profiles", f"{len(config.target_users)} tracked")
        try:
            db = open_db(config)
            assert db is not None
            counts = db.counts()
            row(ok, "Database", f"{config.db_path} · schema v{SCHEMA_VERSION} · {db.size_bytes() / 1_048_576:.1f} MB")
            row(ok, "History", f"{counts['presence']:,} presence intervals · {counts['game_sessions']:,} sessions · "
                f"{counts['activity_points']:,} activity timestamps")
            db.close()
        except (DatabaseError, OSError) as exc:
            row(bad, "Database", str(exc))
        channels = NotificationManager(config.notifiers)
        row(ok, "Notifications", ", ".join(channels.channels) if channels.enabled else "none configured")
        channels.close()
    tz_ok = geo.tz_database_available()
    row(ok if tz_ok else warn, "Time zones", "tz database available" if tz_ok else "missing - pip install tzdata")
    row(ok, "Terminal", f"{console.color_system or 'no colour'} · {console.size.width}×{console.size.height} · {console.encoding}")
    console.print(table)


@cli.command("config-example")
def config_example() -> None:
    """Print an example config.json."""
    click.echo(json.dumps(TrackerConfig.example(), indent=2))


@cli.command(hidden=True)
def version() -> None:
    """Print the version."""
    click.echo(f"steam-tracker {__version__}")


def main() -> None:
    try:
        cli(standalone_mode=True)
    except KeyboardInterrupt:  # pragma: no cover
        err_console.print(Text("Interrupted.", style="muted"))
        raise SystemExit(130) from None


if __name__ == "__main__":  # pragma: no cover
    main()

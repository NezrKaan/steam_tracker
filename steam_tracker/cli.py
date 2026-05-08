"""Command-line interface for Steam Tracker."""
from __future__ import annotations

import asyncio
import csv
import json
import sys
from pathlib import Path
from typing import Optional

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

import typer
from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table

from . import __version__
from . import analyzer
from .config import (
    DiscordNotifierConfig,
    TelegramNotifierConfig,
    TrackerConfig,
)
from .database import Database
from .steam_api import SteamClient
from .tracker import run_with_signals
from .tui import run_dashboard

app = typer.Typer(
    add_completion=False,
    help="Steam Tracker -- async OSINT presence monitor.",
    rich_markup_mode="rich",
)
console = Console()

DEFAULT_CONFIG_PATH = Path("config.json")


def _load(path: Path) -> TrackerConfig:
    try:
        return TrackerConfig.load(path)
    except FileNotFoundError:
        console.print(f"[red]Config not found at {path}.[/] Run [bold]init[/] first.")
        raise typer.Exit(1)


@app.command()
def version() -> None:
    """Print version."""
    console.print(f"steam-tracker [bold cyan]v{__version__}[/]")


@app.command()
def init(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing config."),
) -> None:
    """Interactive first-time configuration."""
    if config_path.exists() and not force:
        console.print(f"[yellow]{config_path} already exists.[/] Pass --force to overwrite.")
        raise typer.Exit(1)

    api_key = Prompt.ask("Steam Web API key").strip()
    if len(api_key) < 10:
        console.print("[red]API key looks invalid.[/]")
        raise typer.Exit(1)

    notifiers: list = []
    if Confirm.ask("Add a Discord webhook?", default=False):
        url = Prompt.ask("Discord webhook URL").strip()
        notifiers.append(DiscordNotifierConfig(webhook_url=url))
    if Confirm.ask("Add a Telegram bot?", default=False):
        token = Prompt.ask("Telegram bot token").strip()
        chat = Prompt.ask("Telegram chat id (e.g. @channel or numeric id)").strip()
        notifiers.append(TelegramNotifierConfig(bot_token=token, chat_id=chat))

    config = TrackerConfig(
        api_key=api_key,
        target_users=[],
        notifiers=notifiers,
    )
    config.save(config_path)
    console.print(f"[green]Saved {config_path}.[/] Add targets with [bold]add[/].")


@app.command("add")
def add_target(
    target: str = typer.Argument(..., help="SteamID64, vanity URL, or full profile URL."),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
) -> None:
    """Resolve and add a new target to monitor."""
    config = _load(config_path)

    async def _resolve() -> Optional[str]:
        async with SteamClient(config.api_key) as client:
            return await client.resolve_vanity_url(target)

    steamid = asyncio.run(_resolve())
    if not steamid:
        console.print(f"[red]Could not resolve[/] {target}")
        raise typer.Exit(1)
    if steamid in config.target_users:
        console.print(f"[yellow]{steamid} already tracked.[/]")
        return
    config.target_users.append(steamid)
    config.save(config_path)
    console.print(f"[green]Added[/] {steamid} (now tracking {len(config.target_users)} targets).")


@app.command("remove")
def remove_target(
    target: str = typer.Argument(..., help="SteamID64 to remove."),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
) -> None:
    """Stop tracking a target."""
    config = _load(config_path)
    if target not in config.target_users:
        console.print(f"[yellow]{target} not in target list.[/]")
        raise typer.Exit(1)
    config.target_users = [t for t in config.target_users if t != target]
    config.save(config_path)
    console.print(f"[green]Removed[/] {target}.")


@app.command("list")
def list_targets(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
) -> None:
    """List currently tracked targets with their last known state."""
    config = _load(config_path)

    async def _list() -> None:
        db = Database(config.database_path)
        await db.connect()
        try:
            table = Table(title="Tracked Targets", header_style="bold")
            table.add_column("SteamID", style="dim")
            table.add_column("Name")
            table.add_column("State")
            table.add_column("Game")
            for sid in config.target_users:
                profile = await db.get_profile(sid)
                if profile:
                    from .models import PersonaState

                    state = PersonaState(profile.personastate).label
                    table.add_row(
                        sid,
                        profile.personaname,
                        state,
                        profile.gameextrainfo or "--",
                    )
                else:
                    table.add_row(sid, "[dim]not yet seen[/]", "--", "--")
            console.print(table)
        finally:
            await db.close()

    asyncio.run(_list())


@app.command()
def run(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    headless: bool = typer.Option(False, "--headless", help="Run without the live TUI."),
) -> None:
    """Start the polling engine."""
    config = _load(config_path)
    try:
        if headless:
            asyncio.run(run_with_signals(config))
        else:
            asyncio.run(run_dashboard(config))
    except KeyboardInterrupt:
        console.print("\n[yellow]Shutting down...[/]")


@app.command("stats")
def stats(
    steamid: Optional[str] = typer.Option(None, "--steamid", "-s"),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
) -> None:
    """Print aggregate statistics over the recorded history."""
    config = _load(config_path)

    async def _stats() -> None:
        db = Database(config.database_path)
        await db.connect()
        try:
            summaries = await analyzer.per_user_summary(db, steamid=steamid)
            length = await analyzer.session_length_stats(db, steamid=steamid)
            distribution = await analyzer.status_distribution(db, steamid=steamid)

            table = Table(title="Per-User Summary", header_style="bold")
            table.add_column("Name")
            table.add_column("SteamID", style="dim")
            table.add_column("Total play")
            table.add_column("Sessions", justify="right")
            table.add_column("Status changes", justify="right")
            table.add_column("Top games")
            for row in summaries:
                top_games = ", ".join(
                    f"{g['name']} ({g['human']})" for g in row["top_games"]
                ) or "--"
                table.add_row(
                    row["personaname"],
                    row["steamid"],
                    row["total_playtime_human"],
                    str(row["session_count"]),
                    str(row["status_changes"]),
                    top_games,
                )
            console.print(table)

            if length.get("count"):
                console.print(
                    f"\n[bold]Session lengths:[/] count={length['count']} "
                    f"min={length['min_human']} median={length['median_human']} "
                    f"mean={length['mean_human']} max={length['max_human']}"
                )
            if distribution:
                dist_table = Table(title="Status distribution", header_style="bold")
                dist_table.add_column("State")
                dist_table.add_column("Transitions into", justify="right")
                for state, count in sorted(
                    distribution.items(), key=lambda kv: kv[1], reverse=True
                ):
                    dist_table.add_row(state, str(count))
                console.print(dist_table)
        finally:
            await db.close()

    asyncio.run(_stats())


@app.command("history")
def history(
    steamid: Optional[str] = typer.Option(None, "--steamid", "-s"),
    limit: int = typer.Option(30, "--limit", "-n"),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
) -> None:
    """Show the most recent merged event timeline."""
    config = _load(config_path)

    async def _history() -> None:
        db = Database(config.database_path)
        await db.connect()
        try:
            events = await analyzer.recent_timeline(db, steamid=steamid, limit=limit)
            table = Table(title=f"Recent events ({len(events)})", header_style="bold")
            table.add_column("Time")
            table.add_column("Type")
            table.add_column("SteamID", style="dim")
            table.add_column("Detail")
            for ev in events:
                table.add_row(ev["occurred_at"], ev["type"], ev["steamid"], ev["summary"])
            console.print(table)
        finally:
            await db.close()

    asyncio.run(_history())


@app.command("heatmap")
def heatmap(
    steamid: str = typer.Argument(..., help="Target steamid for the heatmap."),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
) -> None:
    """Render a 7x24 (weekday x hour) activity heatmap."""
    config = _load(config_path)

    async def _heat() -> None:
        db = Database(config.database_path)
        await db.connect()
        try:
            grid = await analyzer.hourly_activity_heatmap(db, steamid=steamid)
        finally:
            await db.close()

        max_count = max((max(row) for row in grid), default=0)
        if max_count == 0:
            console.print("[yellow]No sessions recorded yet for this user.[/]")
            return

        shades = " .:oO#"
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

        header = "    " + "".join(f"{h:>2}" for h in range(24))
        console.print(f"[bold]{header}[/]")
        for d, row in enumerate(grid):
            line = f"{days[d]} "
            for count in row:
                idx = (
                    0
                    if count == 0
                    else 1 + min(len(shades) - 2, int((count / max_count) * (len(shades) - 1)))
                )
                line += shades[idx] * 2
            console.print(line)
        console.print(f"\n[dim]Peak hour-bucket count: {max_count}[/]")

    asyncio.run(_heat())


@app.command("export")
def export(
    output: Path = typer.Argument(..., help="Output directory for CSV files."),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
) -> None:
    """Export status events, sessions, and profile changes to CSV."""
    config = _load(config_path)
    output.mkdir(parents=True, exist_ok=True)

    async def _export() -> None:
        db = Database(config.database_path)
        await db.connect()
        try:
            status = await db.fetch_status_events(limit=100_000)
            sessions = await db.fetch_sessions(only_closed=False, limit=100_000)
            profile_changes = await db.fetch_profile_changes(limit=100_000)
        finally:
            await db.close()

        _write_csv(output / "status_events.csv", status)
        _write_csv(output / "game_sessions.csv", sessions)
        _write_csv(output / "profile_changes.csv", profile_changes)
        console.print(f"[green]Exported {output.resolve()}[/]")

    asyncio.run(_export())


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


@app.command("config-example")
def config_example() -> None:
    """Print an example config.json to stdout."""
    typer.echo(json.dumps(TrackerConfig.example(), indent=2))


def main() -> None:
    app()


if __name__ == "__main__":
    main()

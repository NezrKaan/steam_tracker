# Steam Tracker v2

Async OSINT presence monitor for Steam profiles. Tracks status transitions, game sessions, and profile metadata changes in real time, persists everything to SQLite, dispatches alerts to Discord/Telegram, and ships with a live terminal dashboard plus statistical analysis tools.

## Installation

```bash
git clone https://github.com/NezrKaan/steam_tracker.git
cd steam_tracker
pip install -e .
```

Requires Python 3.10+ and a Steam Web API key (https://steamcommunity.com/dev/apikey).

## Quick start

```bash
python -m steam_tracker init
python -m steam_tracker add gabelogannewell
python -m steam_tracker run
```

## Commands

| Command | Description |
|---|---|
| init | Interactive first-time configuration. |
| add <target> | Resolve a vanity URL/profile URL/steamid64 and add it. |
| remove <steamid> | Stop tracking a target. |
| list | Show every tracked target with last known state. |
| run | Start the polling engine (`--headless` for daemon mode). |
| stats | Aggregate playtime, session counts, top games. |
| history | Merged chronological event timeline. |
| heatmap <steamid> | Weekday x hour activity heatmap. |
| export <dir> | Dump events/sessions/profile changes to CSV. |
| config-example | Print example config.json. |

## Architecture

- `steam_api.py` -- async Steam Web API client (aiohttp + retry/backoff).
- `database.py` -- async SQLite layer (aiosqlite).
- `tracker.py` -- main polling engine, change detection, alert evaluation.
- `notifiers.py` -- Discord, Telegram, generic webhook fan-out.
- `analyzer.py` -- statistics & merged timeline queries.
- `tui.py` -- Rich live dashboard.
- `cli.py` -- Typer CLI.
- `config.py` -- Pydantic-validated config.
- `models.py` -- dataclasses & PersonaState enum.

## Running as a service

```ini
[Unit]
Description=Steam Tracker
After=network.target

[Service]
Type=simple
User=tracker
WorkingDirectory=/opt/steam_tracker
ExecStart=/usr/bin/python3 -m steam_tracker run --headless
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

## Disclaimer

Only consumes public data from the official Steam Web API. Cannot bypass privacy settings. You are responsible for compliance with the Steam Web API Terms of Use and applicable privacy laws (GDPR, KVKK, etc.). Intended for security research, authorised investigations, and personal use.

## License

MIT.

Author: NezrKaan -- https://nezrkaan.com

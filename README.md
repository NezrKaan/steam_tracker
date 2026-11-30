# Steam Tracker v3

> **Lavirent Challenge 0.1, a free OSINT CTF, opens at 18:00 UK time on Tuesday 1 December 2026.**
> Work out where two photographs were taken, then follow a trail of clues. It runs in the browser with
> nothing to install, everyone who finishes goes on a public board, and there are two prizes for finishers
> until 31 December. Made by the maintainer of this repo.
>
> **[Play at ctf.lavirent.com →](https://ctf.lavirent.com/play)** · [Board](https://ctf.lavirent.com/board) · [Rules](https://ctf.lavirent.com/rules)

An OSINT tool that works out a person's **daily routine** from their **public** Steam presence: when they
usually come online and log off, how their week is shaped, which timezone they most likely live in (with an
honest confidence level), when they are active while appearing offline, and who they spend time with.
It is a **web app** (the main way to use it) with a full **command line** alongside.

Everything comes from the official Steam Web API and only from what the profile owner made public. The
tracker checks presence every 30 seconds and turns it into charts and plain-language conclusions such as
"usually comes online around 09:30 and logs off around 01:00 (their time)" or "rarely online on weekday
daytimes, consistent with work or school hours". Game details (top games, game sessions, library,
achievements) are still collected but hidden by default; switch them on when you need them.

![Tour: overview, a profile's day-by-day timeline with play while appearing offline and tracker downtime, the timezone estimate and who plays together](docs/tour.gif)

## What you get

- **Overview** - live status of everyone you track, how long they have been in that state, online time today
  and when they first came online today, and a 24-hour *day ribbon* showing their typical day in their own
  estimated local time, with the current hour marked.
- **Daily activity** for each profile - a day-by-day timeline of the last two weeks, time online per day, the
  daily rhythm (first and last time online each day), online share by hour, a weekday x hour heatmap, the
  timezone estimate and which devices they use. The top of the page sums it up: online per day, active days,
  when they are usually online, time active while appearing offline. **Every chart carries the conclusions
  drawn from it** ("night owl: 27% of online time falls between 00:00 and 05:00", "online more at weekends",
  ...).
- **Game details, off by default** - top games, game session lengths, library, achievements, Steam level and
  the playtime Steam reports. Turn them on under *Settings → Display → Game details* (`show_games`), or add
  `--game-details` to `report` and `stats`. Nothing is deleted while they are hidden.
- **Look up** any public profile without tracking it: library, achievement and last-played timestamps already
  give a timezone estimate.
- **Play while appearing offline** - when library playtime grows (or an achievement unlocks) while the profile
  showed as offline, that is play in Steam's *Invisible* status or offline mode. It is found, placed on the
  timeline and counted as active time in every chart and estimate. See [how](#play-while-appearing-offline).
- **Tracker downtime is unknown, never offline** - when the tracker was stopped, the computer slept or Steam
  was unreachable, that stretch is marked *not tracked* (with the reason) on a day-by-day timeline and left out
  of every analysis instead of being counted as offline time.
- **Who plays together** - tracked profiles seen in the same lobby or on the same game server, or friends
  playing the same game at the same time.
- **Compare** tracked profiles side by side (online per day, active days, usual hours, timezone), including
  the best time to find most of them online.
- **History** of every recorded event, filterable by profile, type and period.
- **Settings for everything** - Steam Web API key (verified with Steam before it is saved), profiles, polling,
  what to collect, notifications (Discord, Telegram, webhooks, with a test button), alert rules, language,
  theme, timezone, export, web address.
- English and Turkish interface, light and dark theme, keyboard-accessible charts with a table view for each.
- **Reliable tracking** - restart-safe sessions, retries with backoff, Steam rate-limit handling, only one
  tracker per database, automatic migration from v2.

## Install and start

```bash
git clone https://github.com/NezrKaan/steam_tracker.git
cd steam_tracker
pip install -e .
steam-tracker            # opens the web app in your browser
```

Requires Python 3.10+. On the first start the page walks you through adding a free Steam Web API key from
<https://steamcommunity.com/dev/apikey> and the profiles to track. Tracking runs while the app is open;
`Ctrl+C` in the terminal stops it. `python -m steam_tracker` works everywhere `steam-tracker` does.

| Option | |
|---|---|
| `steam-tracker web --port 9000` | another port (the next free one is used when it is taken) |
| `--no-browser` | don't open a browser window |
| `--no-tracking` | start with tracking paused |
| `--host 0.0.0.0` | reachable from other devices; every request then needs the access token that is part of the printed link |
| `-c path/to/config.json` | use another config file (also `STEAM_TRACKER_CONFIG`) |

## Command line

Everything is also available in the terminal. The web app and the commands share the same config file and
database; only one of them can track at a time (a second tracker on the same database refuses to start),
while reports, history and exports can run at any time.

```bash
steam-tracker init                                   # API key + options (validated against Steam)
steam-tracker add https://steamcommunity.com/id/someone 76561197960287930
steam-tracker run                                    # live terminal dashboard, Ctrl+C to stop
steam-tracker report someone                         # full analysis of one profile
```

![Live dashboard](docs/dashboard.png)

| Command | What it does |
|---|---|
| *(none)* / `web` | Opens the web app (see above). |
| `init` | Interactive setup; the key is checked with Steam before it is saved. |
| `add <profile>...` | Track profiles. Accepts profile URLs, custom URL names, SteamID64, `STEAM_0:X:Y`, `[U:1:X]` and friend codes. |
| `remove <profile>...` | Stop tracking (`--purge` also deletes stored history). |
| `list` | Tracked profiles with their last known state. |
| `run` | Live terminal dashboard. `--headless` prints events as log lines (servers/services), `--inline` avoids full-screen mode. |
| `report <profile>` | Everything about one profile: profile, daily activity, rhythm, timezone, appearing offline and tracking gaps, who they play with, events, name history. Works for **any** public profile; tracked ones also use their history. `--game-details` adds games, sessions and library; `--games N` (achievement scan depth), `--offline`, `--json`. Alias: `lookup`. |
| `stats` | Side-by-side comparison of all tracked profiles: online per day, active days, usual hours, play while appearing offline, timezone. `--game-details` adds in-game time, sessions and top game. |
| `history [profile]` | Merged event timeline (`--kind`, `--since 24h`, `-n`). |
| `export <dir>` | All tables as CSV, or one JSON file (`--format json`, `--target`). |
| `doctor` | Checks config, API key, database, tz database and terminal. |
| `config-example` | Prints an example `config.json` with every option. |
| `help` | The command overview. |

## How the timezone estimate works

People are active at characteristic local times: little activity at night, most in the evening.
Steam Tracker builds a 24-hour activity profile in UTC from up to four independent sources:

| Source | What it uses | Notes |
|---|---|---|
| Presence | Live tracking, weighted by state (Online = 1, Away = 0.3, Snooze = 0.05), plus play while appearing offline | Normalised by how long the tracker actually watched each hour, so tracker downtime is never mistaken for sleep. |
| Achievements | Achievement unlock timestamps | Bursts within 10 minutes count once (mass unlocks, tools). |
| Last played | `rtime_last_played` of every game in the library | Available instantly, even for profiles you have never tracked. |
| Friendships | When each friendship was made (`friend_since`) | Weighted lowest: either side may have accepted the request. |

For every UTC offset the profile is correlated with a typical local-time curve of PC users, the result
is bootstrapped (days / events are resampled) to measure stability, and the sources are combined according
to how much data each has.

**Limits - read the confidence, not just the number.** Timing alone cannot tell a night owl from someone
a few zones further west: someone who sleeps 05:00-13:00 looks like a normal sleeper 2-3 hours west.
Therefore:

- *High* confidence requires a clear daily rhythm **and** an independent cross-check: the profile location
  (narrowed to the state or province for the US and Canada, so Texas means UTC-6/-5 rather than "somewhere
  between UTC-10 and UTC-4"), or, when the profile shows no country or one that does not fit, the country
  most of the friends list is in.
- The friends' countries count only when one country holds at least half of the friends who show one, and
  allow *High* only from 75 %. Only the totals are stored ("84 of 103 friends are in Türkiye"), never anything
  about the individual friends; turn it off with `collect.friend_countries`.
- Without any cross-check the best you get is *Medium*, and the likely range is widened by the typical
  sleep-schedule spread.
- When the cross-check is consistent, its offset is used for local times; when it is not, the report says so.
- One or two days of data, or activity spread evenly over 24 hours (e.g. Steam left running), give *Low* or no estimate.

## Play while appearing offline

Steam shows nothing while someone uses the *Invisible* status or Steam's offline mode, but the library keeps
counting. Every library read is stored, so the tracker knows exactly between which two reads the playtime of
a game grew. When the growth cannot be explained, the difference is play while appearing offline:

- Visible play of the same game explains playtime first, including minutes Steam reports up to two hours late.
  Time spent visibly online without a game also counts against it.
- Only time the tracker **saw** as offline can hold hidden play. Time it did not watch (stopped, Steam
  unreachable) absorbs unexplained playtime instead, so a restart never produces false hidden play. As a
  consequence, play in the first two hours after the tracker starts cannot be confirmed.
- An achievement unlocked while the profile appeared offline proves play at that moment, and "last played"
  moving into that time confirms it. When "last played" points to long before the playtime appeared (offline
  mode syncing later), the play cannot be placed and is left out.
- Steam reports whole minutes, so the start and end shown are approximate; the timeline draws hidden play
  hatched and labels it *estimated*.

The result is counted as active (in game) time everywhere: online per day, the heatmap, the daily rhythm and
the timezone estimate. It needs `collect.library` (and is better with `collect.achievements`).

## Data collected

All data comes from official Steam Web API endpoints and only what the profile owner made public.
Private profiles are shown as private; their presence is not recorded because Steam reports them as offline.

| Endpoint | Used for |
|---|---|
| `ISteamUser/GetPlayerSummaries` | status, game, lobby / game server, client flags, profile fields (every poll, 100 profiles per call) |
| `ISteamUser/GetPlayerBans` | VAC / game / community / trade bans |
| `ISteamUser/GetFriendList` | friend count, added / removed friends, friendship times |
| `ISteamUser/GetPlayerSummaries` (friends) | once a day, the country counts of up to 500 friends (5 calls); only the totals are kept |
| `IPlayerService/GetOwnedGames` | library, playtime (Windows / macOS / Linux / Steam Deck), last played |
| `IPlayerService/GetBadges` | level, XP, badges |
| `ISteamUserStats/GetPlayerAchievements` | achievement unlock times (incremental, recently played games first) |
| `ISteamUser/ResolveVanityURL` | custom URL -> SteamID64 |

Deep data refreshes every `deep_refresh_minutes` and is spread over poll cycles, so a few profiles cost
roughly 3-5k API calls per day (Steam's limit is 100k).

## Configuration

Everything below can be changed on the **Settings** page; `config.json` is where it is stored
(relative paths are relative to the config file).

| Key | Default | Description |
|---|---|---|
| `api_key` | - | Steam Web API key. The `STEAM_API_KEY` environment variable overrides it and is never written to disk. |
| `target_users` | `[]` | SteamID64s to track. |
| `poll_interval` | `30` | Seconds between presence checks (10-3600). |
| `deep_refresh_minutes` | `30` | Bans, level, friends, library refresh interval (0 = off). |
| `collect` | all `true` | Toggle `bans`, `level`, `friends`, `library`, `achievements`, `friend_countries`; `achievement_games` = scan depth. |
| `display_timezone` | `"local"` | `"local"`, `"UTC"` or an IANA name such as `"Europe/Istanbul"`. |
| `language` | `"auto"` | Web app language: `"auto"` (browser), `"en"` or `"tr"`. |
| `show_games` | `false` | Show game details (top games, game sessions, library, achievements, Steam level, Steam-reported playtime) in reports. They are collected either way. |
| `notifiers` | `[]` | Discord / Telegram / webhook channels (see `config-example`). |
| `notify_events` | status, game, profile, bans, level, friends, together, hidden, alert | Which events are sent. Status notifications only fire for online/offline, not Away/Snooze churn. |
| `alert_rules` | `[]` | e.g. `{"name": "Late game", "match": {"event_kind": "game", "game": "counter", "between_hours": [1, 6]}}` |
| `web_host`, `web_port` | `127.0.0.1`, `8765` | Where the web app listens. |
| `open_browser`, `autostart` | `true`, `true` | Open the browser / start tracking when the web app starts. |
| `database_path`, `log_file`, `log_level` | | Storage and logging. |

Keep `config.json` private - it is in `.gitignore`. If a key was ever committed, revoke it at
<https://steamcommunity.com/dev/apikey> and create a new one.

## Web app security

- Listens on `127.0.0.1` only by default, and rejects requests whose `Host` header is not local
  (protects against DNS rebinding).
- Changes require a JSON request with a custom header that browsers will not send cross-site, plus a
  same-origin check, so other websites cannot drive the app.
- With `--host 0.0.0.0` (or any non-local address) every request also needs a random per-start token.
- The API key, webhook URLs and bot tokens are never sent back to the browser in full.
- Strict Content-Security-Policy; no external scripts, fonts or trackers. Only profile pictures are loaded
  from Steam's image servers.

## Running as a service

```ini
[Unit]
Description=Steam Tracker
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/steam_tracker
Environment=STEAM_API_KEY=your-key-here
ExecStart=/usr/bin/python3 -m steam_tracker run --headless
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Or run the web app headless and open it from another machine through an SSH tunnel:
`ExecStart=/usr/bin/python3 -m steam_tracker web --no-browser`, then `ssh -L 8765:127.0.0.1:8765 server`.

`report`, `stats`, `history` and `export` can run at the same time as the tracker (SQLite WAL mode).

## Upgrading from v2

Just run v3 against your existing files. `config.json` is read as-is, and the database is migrated in place
on first start (existing profiles, status events, sessions and profile changes are kept). Presence-based
analysis starts accumulating from the first v3 run; play while appearing offline and lobby sightings from the
first 3.2 run (they need data older versions did not record).

## Development

```bash
pip install -e ".[dev]"
pytest
python -m tests.web_demo      # the web app with fictional demo profiles, no API key or network needed
```

The test suite runs fully offline (fake Steam API, synthetic profiles with known time zones), including
end-to-end tests of the web API (security checks, settings, profiles, exports).

## Responsible use

A record of when someone is online says a lot about their life: when they sleep, work and are at home.
Use Steam Tracker on your own accounts, with the consent of the people you track, or in investigations you
are authorised to carry out. Do not use it to stalk, harass or monitor anyone. The tool only consumes public
data from the official Steam Web API and cannot bypass privacy settings; a private profile stays private.
You are responsible for complying with the Steam Web API Terms of Use and applicable privacy laws
(GDPR, KVKK, ...).

## License

MIT, see [LICENSE](LICENSE). Author: NezrKaan - <https://nezrkaan.com>

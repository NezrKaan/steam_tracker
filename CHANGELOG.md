# Changelog

## 3.1.0

### Added
- **Web app**, now the main way to use Steam Tracker: `steam-tracker` with no command (or `steam-tracker web`)
  starts a local server and opens the browser. Pages: Overview (live status, per-profile day ribbon in the
  player's estimated local time, live activity feed), Profile, Look up, Compare, History and Settings.
- First-run setup in the browser: the Steam Web API key is verified with Steam before it is saved, then
  profiles are added. Every option of `config.json` can be changed on the Settings page, including
  notification channels (with a test button), alert rules, language and the web address.
- Charts: time online per day, daily rhythm, online share by hour, weekday x hour heatmap, timezone
  probability and "their day vs. a typical player", games, session lengths, clients/status and Steam playtime.
  Each chart has a table view, hover and keyboard tooltips.
- Conclusions next to the charts they come from, in English and Turkish (night owl, work/school-hours pattern,
  weekend vs. weekday, regular logoff time, trend, idle client, ...). Look-ups without tracking data get a
  conclusion from achievement and last-played times; Compare finds the best time to catch everyone online.
- English and Turkish interface, light and dark theme.
- One tracker per database: a lock file stops the web app and `steam-tracker run` from recording the same
  sessions twice.
- `-c/--config` on the main command, `help` command, `language`, `web_host`, `web_port`, `open_browser`
  and `autostart` settings.

### Changed
- The daily rhythm counts a session that runs past 05:00 towards the evening it started, so night owls no
  longer appear to come online at 05:00.
- "Active days" is counted over the same observed days it is compared with.
- Timezone estimates for newly added profiles are computed right away instead of one profile per cycle.

## 3.0.0

### Added
- Presence intervals: every poll extends a (state, game, client) run, so the database knows exactly when
  the tracker was watching. Analysis never mistakes tracker downtime for inactivity.
- Deep data collection: bans, level/badges, friend list changes, library and playtime growth,
  last-played times and achievement unlock times.
- Timezone estimation from activity timing with bootstrap stability, multi-source evidence,
  profile-country cross-check and explicit confidence / range.
- `report` (alias `lookup`) for any public profile; `stats`, `doctor`, `export --format json`,
  `history --kind/--since`, `remove --purge`.
- Client detection (desktop, mobile, web, Big Picture, VR) from persona-state flags.
- `STEAM_API_KEY` environment variable support; config file is written atomically with private permissions.

### Changed
- New terminal UI: full-screen live dashboard that adapts to the window size, consistent theme that works
  on light and dark terminals, colour never used as the only signal.
- Synchronous core (requests + sqlite3 WAL) instead of aiohttp/aiosqlite; CLI on click; fewer dependencies.
- Game sessions are restart-safe: they resume after a quick restart and are split (marked partial) after a gap.
- Status notifications only for online/offline transitions; Telegram uses HTML formatting (fixes broken
  MarkdownV2 escaping of URLs).
- Alert rule `between_hours` is evaluated in the display timezone instead of UTC.

### Fixed
- Sessions no longer absorb tracker downtime into their duration.
- Profile switches to private no longer produce a burst of "field -> None" changes.
- Avatar CDN host changes are not reported as avatar changes.

### Removed
- Committed runtime files (`config.json`, database, log, `__pycache__`, `egg-info`) - now ignored.

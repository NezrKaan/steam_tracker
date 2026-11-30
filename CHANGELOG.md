# Changelog

## 3.3.1

### Fixed
- **"Quietest hours" on the wrong hours.** The band on *Online by hour of day* came from the timezone
  estimate, which can be based on achievements, last-played times or friendships instead of the presence the
  chart shows. It could land on hours the chart showed at 100% online. The band is now worked out from the
  chart's own data, so it always matches the chart and the "usually offline" sentence under it. Its label
  moved into the legend with the times ("Quietest hours (02:00–11:00)") instead of sitting over the bars.
- **"Most active" picked one stray hour.** Peak and quiet hours were grown around the single highest (or
  lowest) hour, so a profile online ~88% every evening but 90% at 01:00 was "most active 01:00–02:00". They are
  now the longest run of hours near the top (or bottom): "most active 18:00–00:00".
- **Hours that were never observed showed as 0% online** on *Online by hour of day* and in Compare. They are
  now hatched as *not observed*, and their tooltip says so.
- **Time by status left out play while appearing offline.** The *Active* part subtracted that time twice, so
  the three parts added up to less than the time online.

### Added
- A note at the top of the README about Lavirent Challenge 0.1, a free OSINT CTF.

## 3.3.0

Steam Tracker is now built around one question: what does this person's day look like?

### Changed
- **Daily activity first.** The profile page, `report` and `stats` open with online time per day, active days,
  the hours someone is usually online ("09:30–01:00, their time"), time active while appearing offline and the
  timezone estimate. Conclusions are listed in that order too: timezone, schedule, activity, data, profile.
- **Game details are hidden by default.** Top games, game session lengths, library, achievements, Steam level
  and the playtime Steam reports are still collected, but only shown when `show_games` is on (*Settings →
  Display → Game details*) or with `--game-details` on `report` and `stats`. While it is off, the live feed,
  History, the profile timeline, `history` and the terminal dashboard also leave out level, library, playtime
  and achievement events.
- **Wording that could be misread:**
  - "Finished X after 2m" is now "Stopped playing X after 2m": it is the end of a session, not a completed game.
  - "+55m in X" is now "Steam playtime +55m in X": Steam's playtime counter grew, which is not a session.
  - Achievements say "every achievement in N games" instead of "N completed".
  - "Hidden play" is now "played while appearing offline" (or "While offline" where space is short).
  - The profile's country is labelled as the location on the profile, with the state or province when given:
    it is what the profile says, not a verified location.
  - Tables say "Profile" instead of "Player"; the friends' countries chart says how many friends were checked.
- Active days and the "online almost every day" conclusion now share one definition: days with 10+ minutes
  online, out of days tracked for 12+ hours. Before, they could disagree (25/25 vs 23/23).
- Typical first and last online times are rounded to the quarter hour everywhere, so the numbers and the
  sentences match.
- `stats` columns: Profile, Online per day, Active days, Usual hours, While offline, Timezone, Last online
  (plus in-game time, sessions and top game with `--game-details`). The table fits 80 columns.

### Added
- Overview tiles show when each profile first came online today ("3h 16m online today, first at 05:48", or
  "already on at 10:00" when tracking resumed while they were online). Left out when today's online time
  started before midnight.
- Compare shows active days and usual online hours (on their estimated clock when there is one).
- README: a responsible-use section.

## 3.2.0

### Added
- **Play while appearing offline.** Library playtime is now read with a time stamp for every check, so the
  tracker knows between which two reads a game's playtime grew. Growth that visible play cannot explain, while
  the profile showed as offline, is play in Steam's Invisible status or offline mode. Achievement unlocks and
  "last played" times in that period confirm it. A two-hour tolerance covers Steam reporting playtime late.
  The play is drawn on the timeline (hatched, "estimated"), counted as active time in every chart, in
  "online today" and in the timezone estimate, announced as a `hidden` event and shown on the profile tiles.
- **Tracker downtime is recorded as unknown, never as offline.** Every tracker run is stored with a heartbeat.
  When the tracker restarts after a stop, wakes up after the computer slept, or Steam was unreachable for more
  than a few polls, a gap event with the reason is written ("Tracker was not running for 1d 7h"), shown in
  every profile's history, and the time appears as *not tracked* in the charts. Rhythm ends next to a gap
  are marked open and are left out of "usually logs off around ...".
- **Day by day** chart: the last 14 days, every stretch in its state (in game, online, away, offline, played
  while appearing offline, not tracked), with tooltips and a table view.
- **Who plays together.** Lobby and game-server IDs from the presence data are stored; tracked profiles in the
  same lobby or on the same server are playing together (live `together` event and notification, tile badge).
  Friends playing the same game at the same time for 20+ minutes count as "likely". Shown on the profile, in
  Compare and in the CLI report.
- **Friends' countries** as a timezone cross-check: once a day the countries of up to 500 friends are counted
  (only the totals are stored). When the profile shows no country, or one that does not fit, the country most
  friends are in can confirm the estimate. New `collect.friend_countries` setting.
- **Friendship times** (`friend_since`) as a fourth, low-weight timezone source.
- The profile **state/province** (US and Canada) narrows the profile country's timezones.
- CLI: the report has a "Hidden play & tracking gaps" and a "Plays together with" section, `stats` shows hidden
  play, the live dashboard shows who is playing together and recent hidden play.

### Changed
- Every analysis (report, web app, CLI, engine) reads its inputs through one evidence module.
- `remove --purge` and "delete its data" also remove the new tables.
- Database schema version 3 (migrated automatically).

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

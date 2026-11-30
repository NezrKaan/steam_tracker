/* Steam Tracker GUI - strings (English / Turkish) and locale-aware formatting. */
(function () {
  "use strict";

  const EN = {
    "nav.overview": "Overview", "nav.lookup": "Look up", "nav.compare": "Compare", "nav.history": "History", "nav.settings": "Settings",
    "common.loading": "Loading…", "common.back": "Back to the overview", "common.cancel": "Cancel",

    "err.server_unreachable": "Can't reach the Steam Tracker server. Check that it is still running in your terminal.",
    "err.offline": "Can't reach the Steam Tracker server. Check that it is still running in your terminal.",
    "err.no_key": "Add your Steam Web API key in Settings first.",
    "err.no_targets": "Add at least one profile to track first.",
    "err.invalid_key": "Steam rejected this API key. Check it at steamcommunity.com/dev/apikey.",
    "err.invalid_key_format": "A Steam Web API key is 32 characters, using only 0–9 and A–F.",
    "err.not_found": "No Steam profile matches that.",
    "err.steam_unavailable": "Steam's API isn't answering right now. Try again in a minute.",
    "err.csrf": "The request was refused for security reasons. Reload the page.",
    "err.unauthorized": "Open the link printed in the terminal. It includes the access token for this session.",
    "err.forbidden_host": "Open Steam Tracker through 127.0.0.1 or localhost.",
    "err.notify_failed": "The notification service didn't accept the test.",
    "err.internal": "Something went wrong on the server. The log file has the details.",
    "err.busy": "The tracker is still finishing its last check. Try again in a few seconds.",
    "err.cannot_start": "The tracker couldn't start.",
    "err.http": "The server answered with an error.",

    "engine.live": "Tracking live", "engine.reconnecting": "Reconnecting", "engine.error": "Stopped by an error",
    "engine.bad_key": "API key rejected", "engine.locked": "Already tracking in another window", "engine.stopped": "Not tracking", "engine.setup": "Setup needed",
    "engine.next": "next check in {s} s", "engine.start": "Start tracking", "engine.stop": "Stop tracking", "engine.server_down": "Server offline",

    "setup.title": "Set up", "setup.step1": "API key", "setup.step2": "Profiles", "setup.step3": "Done",
    "setup.key_title": "Connect your Steam Web API key",
    "setup.key_intro": "Steam Tracker reads public profile data through Steam's official Web API. The key is free and takes a minute to get.",
    "setup.key_how1": "Sign in with your Steam account and open",
    "setup.key_how2": "Enter any domain name (localhost works) and accept the terms.",
    "setup.key_how3": "Copy the 32-character key and paste it below.",
    "setup.key_placeholder": "32-character key", "setup.verify": "Verify and save",
    "setup.saved_unverified": "Saved. Steam couldn't be reached to verify the key, so it will be checked on the first poll.",
    "setup.key_privacy": "The key is stored only in the config file on this computer and is never shown in full again.",
    "setup.targets_title": "Add the profiles to track",
    "setup.targets_intro": "Paste profile links, custom URL names or SteamIDs, one per line or separated by commas.",
    "setup.add": "Add profiles", "setup.skip": "Skip for now",
    "setup.done_title": "You're set",
    "setup.done_intro": "Tracking runs while Steam Tracker is open. Charts fill in as data arrives; the timezone estimate needs about three days of observation.",
    "setup.open_overview": "Open the overview", "setup.open_settings": "Review settings",

    "add.label": "Steam profile", "add.placeholder": "Profile link, custom name or SteamID",
    "add.placeholder_multi": "https://steamcommunity.com/id/name\n76561197960287930",
    "add.button": "Track", "add.toast": "{n} profiles added", "add.toast_one": "Profile added",
    "add.added": "Added", "add.exists": "Already tracked", "add.not_found": "Not found",

    "overview.title": "Overview", "overview.sub": "Live status of everyone you track", "overview.profiles": "Tracked profiles",
    "overview.feed": "Live activity", "overview.feed_empty": "Status changes and game sessions appear here as they happen.",
    "overview.empty": "No profiles yet", "overview.empty_hint": "Add a profile link above to start tracking.",
    "count.ingame": "in game", "count.online": "online", "count.away": "away", "count.offline": "offline",

    "state.ingame": "In game", "state.online": "Online", "state.away": "Away", "state.busy": "Busy", "state.snooze": "Snooze",
    "state.offline": "Offline", "state.private": "Private profile", "state.unknown": "Unknown", "state.missing": "Not found",
    "state.waiting": "Waiting for the first check", "state.trade": "Looking to trade", "state.lfg": "Looking to play",
    "statel.online": "Online", "statel.away": "Away", "statel.busy": "Busy", "statel.snooze": "Snoozing",

    "tile.ban": "Ban on record", "tile.playing_for": "Playing for {d}", "tile.state_for": "{state} for {d}",
    "tile.last_online": "Last online {ago}", "tile.today": "{d} online today", "tile.their_time": "Their time",

    "client.desktop": "Desktop", "client.mobile": "Mobile app", "client.web": "Browser", "client.bigpicture": "Big Picture", "client.vr": "VR",

    "ribbon.aria": "How often they are online at each hour of their day",
    "ribbon.caption": "Their typical day; darker means online more often", "ribbon.now": "The line marks the current hour",

    "profile.refresh": "Refresh from Steam", "profile.refreshed": "Updated from Steam", "profile.export": "Export data",
    "profile.remove": "Stop tracking", "profile.remove_confirm": "Stop tracking {name}?",
    "profile.remove_body": "Tracking stops right away. Its history stays available unless you delete it too.",
    "profile.purge_label": "Also delete everything recorded for this profile (can't be undone)",
    "profile.removed": "Stopped tracking {name}", "profile.purged": "Stopped tracking {name} and deleted its data", "profile.open_steam": "Steam profile", "profile.tracked": "Tracked",
    "profile.not_tracked": "Not tracked", "profile.no_data": "Not enough data yet. Charts appear after the first few checks.",
    "profile.events": "Recent events", "profile.names": "Name history", "profile.history_section": "History",

    "kpi.online_per_day": "Online per day", "kpi.over_days": "average over {n} days", "kpi.over_days_one": "over 1 day",
    "kpi.in_game_per_day": "In game per day", "kpi.share": "{p} of their online time",
    "kpi.median_session": "Typical game session", "kpi.sessions": "median of {n} sessions", "kpi.sessions_one": "from 1 session",
    "kpi.active_days": "Active days", "kpi.active_hint": "days with 10+ min online, of days tracked 12+ hours",
    "kpi.library": "Library", "kpi.library_hours": "{h} hours played", "kpi.level": "Steam level",
    "kpi.badges": "{n} badges", "kpi.badges_one": "1 badge",

    "clock.their_time": "Their local time, estimated",
    "clock.theirs": "their estimated local time ({tz})", "clock.yours": "your time ({tz})",

    "insight.title": "What the data says",
    "insight.none": "Nothing stands out yet. Insights appear once there's about a day of data.",
    "insight.see_chart": "Show the chart",

    "facts.title": "Profile", "facts.visibility": "Visibility", "facts.country": "Country", "facts.location": "Location on profile", "facts.realname": "Real name",
    "facts.account": "Account age", "facts.bans": "Bans", "facts.no_bans": "None on record",
    "facts.vac": "{n} VAC bans", "facts.vac_one": "1 VAC ban", "facts.game_bans": "{n} game bans", "facts.game_bans_one": "1 game ban",
    "facts.community_ban": "community ban", "facts.trade_ban": "trading {s}", "facts.friends": "Friends", "facts.private": "Private",
    "facts.library": "Library", "facts.library_val": "{n} games, {played} played, {h} hours",
    "facts.platforms": "Played on", "facts.last_played": "Last played", "facts.achievements": "Achievements",
    "facts.achievements_val": "{n} unlocked across {g} games; every achievement in {p}",
    "facts.last_logoff": "Last logoff", "facts.tracked_since": "Tracked since",
    "economy.probation": "on probation", "economy.banned": "banned", "economy.none": "normal",
    "visibility.Public": "Public", "visibility.Friends only": "Friends only", "visibility.Private": "Private",

    "chart.section": "Daily activity",
    "chart.daily": "Time online per day", "chart.daily_sub": "Hours online on each calendar day. Clock: {clock}.",
    "chart.partial_day": "partly observed",
    "chart.rhythm": "Daily rhythm", "chart.rhythm_sub": "First and last time online each day; days start at 05:00. Clock: {clock}.",
    "chart.rhythm_window": "online window", "chart.night": "after midnight",
    "chart.hourly": "Online by hour of day", "chart.hourly_sub": "Share of the observed time they were online. Clock: {clock}.",
    "chart.quiet": "Quietest hours ({range})",
    "chart.heatmap": "Week at a glance", "chart.heatmap_sub": "Online share by weekday and hour. Clock: {clock}.",
    "chart.online_pct": "{p} online",
    "chart.points": "Activity timestamps by hour", "chart.points_sub": "Achievement unlocks and last-played times. Clock: {clock}.",
    "chart.games_tracked": "Games played while tracked", "chart.games_recent": "Last two weeks, reported by Steam",
    "chart.games_all": "Most played of all time",
    "chart.sessions": "Game session lengths", "chart.sessions_sub": "How long each tracked game session lasted",
    "chart.clients": "Where and how they're online", "chart.clients_sub": "Hours online by Steam client and by status",
    "chart.clients_device": "By client", "chart.clients_state": "By status",
    "chart.playtime": "Playtime reported by Steam", "chart.playtime_sub": "Daily increase in total playtime across the library",

    "legend.in_game": "In game", "legend.online_other": "Online, not in game", "legend.total_online": "Online in total",
    "legend.online_share": "Online", "legend.less": "Less", "legend.more": "more", "legend.not_observed": "Not observed",
    "legend.events": "Timestamps", "legend.sessions": "Game sessions", "legend.played": "Played", "legend.active": "Active",
    "legend.idle": "Away or snoozing",

    "tbl.date": "Date", "tbl.observed": "Observed", "tbl.first_online": "First online", "tbl.last_online": "Last online",
    "tbl.hour": "Hour", "tbl.day": "Day", "tbl.game": "Game", "tbl.hours": "Hours", "tbl.length": "Length", "tbl.part": "Part",
    "tbl.player": "Profile", "tbl.top_game": "Top game", "tbl.timezone": "Timezone (estimated)",
    "fig.table": "Table", "fig.chart": "Chart",

    "conf.high": "High confidence", "conf.medium": "Medium confidence", "conf.low": "Low confidence", "conf.none": "No estimate",
    "conf.high.hint": "A clear daily rhythm, confirmed by the location on the profile or by where most friends are.",
    "conf.medium.hint": "Likely, but a different sleep schedule would also fit the data.",
    "conf.low.hint": "A rough guess. More data is needed.", "conf.none.hint": "Not enough data for an estimate.",

    "tz.title": "Timezone estimate",
    "tz.sub": "Worked out from when they are online. Someone who is up at night or works shifts will look shifted, so read it as an estimate.",
    "tz.none": "Not enough data yet. The estimate needs about three days of tracking or a public achievement history.",
    "tz.range": "plausible range {r}",
    "tz.basis_match": "Their activity fits a normal day in {country}, the location on their profile.",
    "tz.basis_near": "Activity alone points to {a}. {country}, the location on their profile, uses {c}, so that is shown.",
    "tz.basis_mismatch": "Their activity doesn't fit {country} ({zones}). The location on the profile may be out of date, or they keep unusual hours.",
    "tz.basis_only": "Based on activity alone; the profile shows no country.",
    "tz.dist": "How likely each UTC offset is", "tz.fit": "Their day compared with a typical daily rhythm",
    "tz.fit_observed": "Their activity", "tz.fit_typical": "Typical day",
    "tz.probability": "Probability", "tz.offset": "UTC offset", "tz.local": "their time",
    "tz.source": "Evidence", "tz.samples": "Amount", "tz.points_to": "Points to", "tz.stability": "Agreement",
    "tz.src.presence": "Online presence", "tz.src.achievements": "Achievement unlocks", "tz.src.last_played": "Last-played times",
    "tz.unit.presence": "days", "tz.unit.achievements": "unlocks", "tz.unit.last_played": "games",
    "tz.not_used": "not used: {why}", "tz.reason_few": "too little data", "tz.reason_flat": "no clear daily rhythm",
    "tz.reason_coverage": "too few hours of the day covered", "tz.reason_none": "no data",
    "tz.same_clock": "Places on the same clock right now",
    "tz.caveat": "Night owls, shift workers and people on holiday all shift the pattern. Treat this as a lead, not proof.",

    "lookup.title": "Look up a profile", "lookup.sub": "A one-off report for any public Steam profile, without tracking it.",
    "lookup.label": "Steam profile", "lookup.placeholder": "Profile link, custom name or SteamID", "lookup.button": "Look up",
    "lookup.working": "Collecting data from Steam…", "lookup.track": "Track this profile",

    "compare.title": "Compare", "compare.sub": "Tracked profiles side by side", "compare.period": "Period", "compare.days": "{n} days",
    "compare.online_chart": "Online per day", "compare.online_chart_sub": "Average over the last {n} days",
    "compare.rhythm": "Daily rhythm",
    "compare.rhythm_hint": "Online share by hour, all in your time, so you can see when everyone is usually on.",
    "compare.rhythm_sub": "Your time ({tz})",
    "compare.most": "{name} is online the most: {d} a day.", "compare.least": "{name} is online the least: {d} a day.",
    "compare.overlap": "Best time to find most of them online: {window} your time ({tz}), when {n} of {total} are usually on.",
    "compare.overlap_all": "Best time to find all {total} online: {window} your time ({tz}).",
    "compare.overlap_none": "Their usual online hours hardly overlap.",
    "compare.zones": "They are spread over {n} timezones: {list}.",

    "history.title": "History", "history.sub": "Everything recorded, newest first", "history.profile": "Profile",
    "history.all_profiles": "All profiles", "history.period": "Period", "history.kinds": "Event types",
    "history.empty": "Nothing recorded for these filters.", "history.more": "Show older events",
    "history.since.24h": "Last 24 hours", "history.since.7d": "Last 7 days", "history.since.30d": "Last 30 days",
    "history.since.90d": "Last 90 days", "history.since.all": "All time",

    "kind.play": "Started playing", "kind.stop": "Stopped playing", "kind.status": "Status", "kind.profile": "Profile",
    "kind.bans": "Bans", "kind.level": "Level", "kind.friends": "Friends", "kind.library": "Library", "kind.playtime": "Steam playtime",
    "kind.achievements": "Achievements", "kind.new": "Tracking", "kind.alert": "Alert", "kind.error": "Error", "kind.info": "Notice",

    "event.play": "started playing {game}", "event.play_already": "was already playing {game}",
    "event.stop": "stopped playing {game} after {d}", "event.status": "{old} → {new}", "event.new": "is now being tracked",
    "event.alert": "matched the rule “{rule}”",

    "notify.status": "Status changes", "notify.game": "Starting and stopping games", "notify.profile": "Profile changes",
    "notify.bans": "Bans", "notify.level": "Level ups", "notify.friends": "Friend list", "notify.library": "Library",
    "notify.achievements": "Achievements", "notify.alert": "Alert rules",

    "settings.title": "Settings", "settings.sub": "Everything here is saved to your config file.",
    "settings.save": "Save changes", "settings.saved": "Settings saved", "settings.unsaved": "Unsaved changes",
    "settings.discard": "Discard", "overview.feed_all": "See everything in History",
    "settings.save_first": "Save your changes first, then send a test.",
    "settings.api_key": "Steam Web API key",
    "settings.api_key_lead": "Needed for every request to Steam. It stays in the config file on this computer.",
    "settings.current_key": "Current key", "settings.no_key": "No key yet. Tracking can't start without one.",
    "settings.key_env": "from the STEAM_API_KEY environment variable", "settings.key_file": "stored in the config file",
    "settings.remove_key": "Remove key", "settings.remove_key_confirm": "Remove the API key? Tracking stops until you add one again.",
    "settings.replace_key": "Replace key", "settings.new_key": "New key", "settings.enter_key": "Key",
    "settings.key_where": "Get one at", "settings.key_saved": "API key saved",
    "settings.profiles": "Tracked profiles",
    "settings.profiles_lead": "Removing a profile stops tracking it. You can also delete its stored history.",
    "settings.tracking": "Tracking", "settings.tracking_lead": "How often Steam is checked and what is collected.",
    "settings.poll": "Check every",
    "settings.poll_desc": "Each check is a single API call for up to 100 profiles. Steam allows 100,000 calls a day.",
    "settings.deep": "Refresh details every", "settings.deep_desc": "Bans, level, friends, library and achievements. 0 turns this off.",
    "settings.collect": "Collect", "settings.collect_desc": "Extra data used in the analysis.",
    "settings.ach_games": "Achievement scan",
    "settings.ach_games_desc": "How many recently played games to scan for unlock times. After presence, they are the strongest timezone evidence.",
    "settings.profile_changes": "Record profile changes", "settings.profile_changes_desc": "Name, avatar, country and other public fields.",
    "settings.autostart": "Start tracking automatically",
    "settings.autostart_desc": "When Steam Tracker opens with a key and at least one profile.",
    "collect.bans": "Bans", "collect.level": "Level and badges", "collect.friends": "Friend list",
    "collect.library": "Library and playtime", "collect.achievements": "Achievement unlock times",
    "unit.seconds": "seconds", "unit.minutes": "minutes", "unit.games": "games",
    "settings.display": "Display", "settings.language": "Language", "lang.auto": "Match the browser",
    "settings.theme": "Theme", "settings.theme_desc": "Saved in this browser.",
    "theme.system": "Match the system", "theme.light": "Light", "theme.dark": "Dark",
    "settings.display_tz": "Your timezone", "settings.display_tz_desc": "Used for everything shown in “your time”, here and in the CLI.",
    "settings.tz_local": "This computer's timezone",
    "settings.notifications": "Notifications", "settings.notifications_lead": "Send events to Discord, Telegram or any webhook.",
    "settings.no_channels": "No channels yet.", "settings.add_channel": "Add channel",
    "settings.discord_desc": "Paste a channel webhook URL (Server settings → Integrations → Webhooks).",
    "settings.telegram_desc": "Create a bot with @BotFather, then add the chat ID that should receive the messages.",
    "settings.webhook_desc": "Receives a JSON POST request for every event.",
    "settings.discord_url": "Webhook URL", "settings.discord_name": "Bot name", "settings.telegram_token": "Bot token",
    "settings.telegram_chat": "Chat ID", "settings.webhook_url": "URL", "settings.enabled": "On",
    "settings.test": "Send test", "settings.test_ok": "Test sent", "settings.remove": "Remove",
    "settings.notify_events": "Send these events", "settings.notify_events_desc": "Applies to every channel.",
    "settings.alerts": "Alert rules",
    "settings.alerts_lead": "Raise an alert when something specific happens, such as a profile starting a game late at night.",
    "settings.add_alert": "Add rule", "settings.new_alert": "New rule", "settings.alert_name": "Rule name",
    "settings.alert_when": "When", "settings.alert_game": "starts a game", "settings.alert_status": "changes status",
    "settings.alert_who": "Profile", "settings.alert_game_ph": "Game name contains (optional)",
    "settings.alert_between": "Only between", "settings.alert_from": "From hour", "settings.alert_to": "To hour",
    "settings.alert_local": "your time",
    "settings.data": "Data and app", "settings.export": "Export everything",
    "settings.export_desc": "All tracked data as CSV files in a zip, or as one JSON file.",
    "settings.files": "Files", "settings.config_file": "Config", "settings.database": "Database",
    "settings.web": "Web address",
    "settings.web_desc": "Takes effect after restarting Steam Tracker. Keep 127.0.0.1 unless another device needs access.",
    "settings.host": "Host", "settings.open_browser": "Open the browser on start",
    "settings.advanced": "Advanced", "settings.advanced_lead": "Changes here take effect after restarting Steam Tracker.",
    "settings.database_desc": "Relative paths are relative to the config file. The current database is not moved.",
    "settings.log_level": "Log detail", "settings.log_level_desc": "How much is written to tracker.log. DEBUG helps when reporting a problem.",
    "settings.no_tzdata": "Named timezones aren't available on this system. Install the tzdata package (pip install tzdata) to use them.",

    // v3.2: hidden play, tracker gaps, playing together, friends' countries
    "kind.together": "Playing together", "kind.hidden": "Played while appearing offline", "kind.gap": "Not tracked",
    "event.together": "started playing {game} with {name} (same {basis})",
    "event.hidden": "played {game} while appearing offline, about {d}",
    "event.gap_stopped": "Tracker was not running for {d}. That time is unknown, not offline.",
    "event.gap_paused": "Tracker was paused for {d} (computer asleep?). That time is unknown, not offline.",
    "event.gap_unreachable": "Steam was unreachable for {d}. That time is unknown, not offline.",
    "event.gap_unknown": "No data for {d}. That time is unknown, not offline.",
    "basis.lobby": "lobby", "basis.server": "server",
    "notify.together": "Playing together", "notify.hidden": "Playing while appearing offline",
    "tile.together": "Playing together with {names}", "tile.hidden": "Played {game} while appearing offline {ago}",
    "tile.hidden_today": "{d} of it while appearing offline",
    "kpi.hidden": "While appearing offline", "kpi.hidden_sub": "played, counted as active time",
    "kpi.untracked": "Not tracked", "kpi.untracked_sub": "unknown time, never counted as offline",
    "chart.strips": "Day by day", "chart.strips_sub": "Every stretch of the last {n} days in its state. Clock: {clock}.",
    "chart.strips_foot": "Play while appearing offline is estimated from library playtime and achievement times, so its start and end are approximate. Empty space means there is no data yet.",
    "legend.offline": "Offline", "legend.hidden": "Played while appearing offline (estimated)", "legend.untracked": "Not tracked (unknown)",
    "legend.hidden_short": "While appearing offline",
    "strip.game": "In game", "strip.online": "Online", "strip.idle": "Away or snoozing", "strip.offline": "Offline",
    "strip.hidden": "Played while appearing offline", "strip.untracked": "Not tracked", "strip.estimated": "estimated from library playtime",
    "reason.stopped": "Tracker was not running", "reason.paused": "Tracker was paused (computer asleep?)",
    "reason.unreachable": "Steam was unreachable", "reason.unknown": "No data for this time",
    "chart.untracked_part": "not tracked", "rhythm.open_start": "tracker was off before this: may have come online earlier",
    "rhythm.open_end": "tracker was off after this: may have stayed online longer",
    "rhythm.legend_open": "Dotted end: tracker was off there", "rhythm.legend_gap": "Not tracked",
    "chart.together": "Played together", "chart.together_sub": "With other tracked profiles in this period",
    "together.confirmed": "Same lobby or server", "together.likely": "Friends in the same game",
    "together.sessions": "{n} sessions, latest {ago}", "together.sessions_one": "1 session, {ago}", "together.mostly": "mostly {game}",
    "together.now": "{n} sessions, together right now", "rhythm.live": "still online",
    "together.foot": "Same lobby or server: Steam reported both in it at the same time. Friends in the same game: friends playing the same game at the same time for at least 20 minutes.",
    "chart.friends": "Friends' countries", "chart.friends_sub": "{n} of the {total} friends checked show a country on their profile",
    "chart.friends_foot": "Only these totals are stored, nothing about individual friends.", "friends.other": "Other countries",
    "tz.src.friends": "Friendship times", "tz.unit.friends": "friendships",
    "tz.checks": "Cross-checks", "tz.check_profile": "Profile location", "tz.check_friends": "Where most friends are",
    "tz.check_friends_val": "{country}, {share} of friends", "tz.check_yes": "fits", "tz.check_no": "doesn't fit", "tz.check_unset": "not set",
    "tz.basis_friends": "Their activity fits where most of their friends are: {country} ({share} of friends with a country).",
    "facts.friend_countries": "Friends' countries", "facts.friend_countries_val": "{share} {country} ({n} with a country)",
    "facts.hidden": "Played while appearing offline", "facts.untracked": "Not tracked",
    "compare.hidden": "While appearing offline", "compare.together": "Who plays together",
    "compare.together_sub": "Tracked profiles seen in the same lobby or server, or friends playing the same game at the same time",
    "compare.together_none": "No two tracked profiles have played together in this period.",
    "collect.friend_countries": "Friends' countries (totals only)",
    "settings.friend_countries_desc": "Once a day, counts how many friends list each country, to cross-check the timezone. Only the totals are stored.",
    "settings.hidden_note": "Play while appearing offline is found by comparing library playtime with the times a profile showed as offline. It needs the library to be collected.",

    // v3.3: daily activity first, game details optional
    "event.playtime": "Steam counted {d} more playtime in {game}",
    "kpi.usual": "Usually online", "kpi.usual_sub": "first to last online, {clock}", "kpi.timezone": "Timezone estimate",
    "clock.theirs_short": "their time", "clock.yours_short": "your time",
    "tile.today_first": "{d} online today, first at {t}", "tile.today_already": "{d} online today, already on at {t}",
    "games.off": "Game details such as top games, game sessions and the library are hidden.", "games.off_link": "Show them in Settings",
    "compare.foot": "Active days: days with 10+ min online, of days tracked 12+ hours. Usually online: median first and last time online, in their estimated time where there is a timezone estimate, otherwise in yours.",
    "settings.show_games": "Game details",
    "settings.show_games_desc": "Top games, game sessions, library, achievements, Steam level and Steam-reported playtime. Off by default, so reports start with daily activity.",
    "chart.games_section": "Game details", "chart.games_section_sub": "Shown because game details are on in Settings.",
  };

  const TR = {
    "nav.overview": "Genel bakış", "nav.lookup": "Profil sorgula", "nav.compare": "Karşılaştır", "nav.history": "Geçmiş", "nav.settings": "Ayarlar",
    "common.loading": "Yükleniyor…", "common.back": "Genel bakışa dön", "common.cancel": "İptal",

    "err.server_unreachable": "Steam Tracker sunucusuna ulaşılamıyor. Terminalde hâlâ çalıştığından emin olun.",
    "err.offline": "Steam Tracker sunucusuna ulaşılamıyor. Terminalde hâlâ çalıştığından emin olun.",
    "err.no_key": "Önce Ayarlar'dan Steam Web API anahtarınızı ekleyin.",
    "err.no_targets": "Önce takip edilecek en az bir profil ekleyin.",
    "err.invalid_key": "Steam bu API anahtarını kabul etmedi. steamcommunity.com/dev/apikey adresinden kontrol edin.",
    "err.invalid_key_format": "Steam Web API anahtarı yalnızca 0–9 ve A–F karakterlerinden oluşan 32 karakterdir.",
    "err.not_found": "Bununla eşleşen bir Steam profili bulunamadı.",
    "err.steam_unavailable": "Steam API'si şu anda yanıt vermiyor. Bir dakika sonra tekrar deneyin.",
    "err.csrf": "İstek güvenlik nedeniyle reddedildi. Sayfayı yenileyin.",
    "err.unauthorized": "Terminalde yazan bağlantıyı açın. Bu oturumun erişim anahtarı o bağlantıda.",
    "err.forbidden_host": "Steam Tracker'ı 127.0.0.1 ya da localhost üzerinden açın.",
    "err.bad_request": "İstekte eksik ya da hatalı bir bilgi var.",
    "err.invalid_settings": "Bazı ayarlar geçersiz.",
    "err.notify_failed": "Bildirim servisi testi kabul etmedi.",
    "err.internal": "Sunucuda bir hata oluştu. Ayrıntılar günlük dosyasında.",
    "err.busy": "İzleyici son kontrolünü bitiriyor. Birkaç saniye sonra tekrar deneyin.",
    "err.cannot_start": "İzleyici başlatılamadı.",
    "err.http": "Sunucu bir hatayla yanıt verdi.",

    "engine.live": "Canlı takip", "engine.reconnecting": "Yeniden bağlanıyor", "engine.error": "Bir hata nedeniyle durdu",
    "engine.bad_key": "API anahtarı reddedildi", "engine.locked": "Başka bir pencerede zaten takip ediliyor", "engine.stopped": "Takip kapalı", "engine.setup": "Kurulum gerekli",
    "engine.next": "sonraki kontrol {s} sn", "engine.start": "Takibi başlat", "engine.stop": "Takibi durdur", "engine.server_down": "Sunucu kapalı",

    "setup.title": "Kurulum", "setup.step1": "API anahtarı", "setup.step2": "Profiller", "setup.step3": "Hazır",
    "setup.key_title": "Steam Web API anahtarınızı bağlayın",
    "setup.key_intro": "Steam Tracker herkese açık profil verilerini Steam'in resmi Web API'si üzerinden okur. Anahtar ücretsizdir ve almak bir dakika sürer.",
    "setup.key_how1": "Steam hesabınızla giriş yapıp şu sayfayı açın:",
    "setup.key_how2": "Alan adı olarak herhangi bir şey yazın (localhost olur) ve koşulları kabul edin.",
    "setup.key_how3": "32 karakterlik anahtarı kopyalayıp aşağıya yapıştırın.",
    "setup.key_placeholder": "32 karakterlik anahtar", "setup.verify": "Doğrula ve kaydet",
    "setup.saved_unverified": "Kaydedildi. Steam'e ulaşılamadığı için anahtar ilk kontrolde doğrulanacak.",
    "setup.key_privacy": "Anahtar yalnızca bu bilgisayardaki ayar dosyasında saklanır ve bir daha tam olarak gösterilmez.",
    "setup.targets_title": "Takip edilecek profilleri ekleyin",
    "setup.targets_intro": "Profil bağlantılarını, özel URL adlarını ya da SteamID'leri yapıştırın; her satıra bir tane ya da virgülle ayırarak.",
    "setup.add": "Profilleri ekle", "setup.skip": "Şimdilik geç",
    "setup.done_title": "Her şey hazır",
    "setup.done_intro": "Takip, Steam Tracker açık olduğu sürece çalışır. Grafikler veri geldikçe dolar; saat dilimi tahmini için yaklaşık üç günlük gözlem gerekir.",
    "setup.open_overview": "Genel bakışı aç", "setup.open_settings": "Ayarları gözden geçir",

    "add.label": "Steam profili", "add.placeholder": "Profil bağlantısı, özel ad ya da SteamID",
    "add.placeholder_multi": "https://steamcommunity.com/id/kullanici\n76561197960287930",
    "add.button": "Takip et", "add.toast": "{n} profil eklendi",
    "add.added": "Eklendi", "add.exists": "Zaten takipte", "add.not_found": "Bulunamadı",

    "overview.title": "Genel bakış", "overview.sub": "Takip ettiğiniz herkesin anlık durumu", "overview.profiles": "Takip edilen profiller",
    "overview.feed": "Canlı akış", "overview.feed_empty": "Durum değişiklikleri ve oyun oturumları gerçekleştikçe burada görünür.",
    "overview.empty": "Henüz profil yok", "overview.empty_hint": "Takibe başlamak için yukarıya bir profil bağlantısı ekleyin.",
    "count.ingame": "oyunda", "count.online": "çevrimiçi", "count.away": "uzakta", "count.offline": "çevrimdışı",

    "state.ingame": "Oyunda", "state.online": "Çevrimiçi", "state.away": "Uzakta", "state.busy": "Meşgul", "state.snooze": "Uykuda",
    "state.offline": "Çevrimdışı", "state.private": "Gizli profil", "state.unknown": "Bilinmiyor", "state.missing": "Bulunamadı",
    "state.waiting": "İlk kontrol bekleniyor", "state.trade": "Takas arıyor", "state.lfg": "Oyun arıyor",
    "statel.online": "çevrimiçi", "statel.away": "uzakta", "statel.busy": "meşgul", "statel.snooze": "uykuda",

    "tile.ban": "Yasak kaydı var", "tile.playing_for": "{d} süredir oyunda", "tile.state_for": "{d} süredir {state}",
    "tile.last_online": "Son görülme {ago}", "tile.today": "Bugün {d} çevrimiçi", "tile.their_time": "Yerel saati",

    "client.desktop": "Masaüstü", "client.mobile": "Mobil uygulama", "client.web": "Tarayıcı", "client.bigpicture": "Big Picture", "client.vr": "VR",

    "ribbon.aria": "Gününün her saatinde ne sıklıkla çevrimiçi olduğu",
    "ribbon.caption": "Tipik bir günü; koyu renk daha sık çevrimiçi demek", "ribbon.now": "Çizgi şu anki saati gösterir",

    "profile.refresh": "Steam'den yenile", "profile.refreshed": "Steam'den güncellendi", "profile.export": "Verileri dışa aktar",
    "profile.remove": "Takibi bırak", "profile.remove_confirm": "{name} takipten çıkarılsın mı?",
    "profile.remove_body": "Takip hemen durur. Silmediğiniz sürece geçmişi görüntülenmeye devam eder.",
    "profile.purge_label": "Bu profil için kaydedilen her şeyi de sil (geri alınamaz)",
    "profile.removed": "{name} artık takip edilmiyor", "profile.purged": "{name} takipten çıkarıldı ve verileri silindi", "profile.open_steam": "Steam profili", "profile.tracked": "Takipte",
    "profile.not_tracked": "Takipte değil", "profile.no_data": "Henüz yeterli veri yok. Grafikler ilk birkaç kontrolden sonra görünür.",
    "profile.events": "Son olaylar", "profile.names": "İsim geçmişi", "profile.history_section": "Geçmiş",

    "kpi.online_per_day": "Günlük çevrimiçi", "kpi.over_days": "{n} günün ortalaması",
    "kpi.in_game_per_day": "Günlük oyunda", "kpi.share": "çevrimiçi sürenin {p} kadarı",
    "kpi.median_session": "Tipik oyun oturumu", "kpi.sessions": "{n} oturumun ortancası",
    "kpi.active_days": "Aktif günler", "kpi.active_hint": "en az 12 saat takip edilen günlerden, 10+ dk çevrimiçi olunanlar",
    "kpi.library": "Kütüphane", "kpi.library_hours": "{h} saat oynanmış", "kpi.level": "Steam seviyesi", "kpi.badges": "{n} rozet",

    "clock.their_time": "Tahmini yerel saati",
    "clock.theirs": "onun tahmini yerel saati ({tz})", "clock.yours": "sizin saatiniz ({tz})",

    "insight.title": "Verilerden çıkarımlar",
    "insight.none": "Henüz öne çıkan bir şey yok. Yaklaşık bir günlük veriden sonra çıkarımlar görünür.",
    "insight.see_chart": "Grafiği göster",

    "facts.title": "Profil", "facts.visibility": "Görünürlük", "facts.country": "Ülke", "facts.location": "Profildeki konum", "facts.realname": "Gerçek ad",
    "facts.account": "Hesap yaşı", "facts.bans": "Yasaklar", "facts.no_bans": "Kayıt yok",
    "facts.vac": "{n} VAC yasağı", "facts.game_bans": "{n} oyun yasağı", "facts.community_ban": "topluluk yasağı",
    "facts.trade_ban": "takas: {s}", "facts.friends": "Arkadaşlar", "facts.private": "Gizli",
    "facts.library": "Kütüphane", "facts.library_val": "{n} oyun, {played} oynanmış, {h} saat",
    "facts.platforms": "Oynadığı sistemler", "facts.last_played": "Son oynadığı", "facts.achievements": "Başarımlar",
    "facts.achievements_val": "{g} oyunda {n} başarım; {p} oyunda tüm başarımlar açık",
    "facts.last_logoff": "Son çıkış", "facts.tracked_since": "Takip başlangıcı",
    "economy.probation": "deneme süresinde", "economy.banned": "yasaklı", "economy.none": "normal",
    "visibility.Public": "Herkese açık", "visibility.Friends only": "Yalnızca arkadaşlar", "visibility.Private": "Gizli",

    "chart.section": "Günlük aktivite",
    "chart.daily": "Günlük çevrimiçi süre", "chart.daily_sub": "Her takvim gününde çevrimiçi geçen saatler. Saat: {clock}.",
    "chart.partial_day": "kısmen gözlendi",
    "chart.rhythm": "Günlük ritim", "chart.rhythm_sub": "Her gün ilk ve son çevrimiçi olduğu saatler; günler 05:00'te başlar. Saat: {clock}.",
    "chart.rhythm_window": "çevrimiçi aralığı", "chart.night": "gece yarısından sonra",
    "chart.hourly": "Saatlere göre çevrimiçi olma", "chart.hourly_sub": "Gözlenen sürenin ne kadarında çevrimiçiydi. Saat: {clock}.",
    "chart.quiet": "En sessiz saatler ({range})",
    "chart.heatmap": "Haftalık görünüm", "chart.heatmap_sub": "Gün ve saate göre çevrimiçi olma oranı. Saat: {clock}.",
    "chart.online_pct": "{p} çevrimiçi",
    "chart.points": "Saatlere göre etkinlik izleri", "chart.points_sub": "Başarım açma ve son oynama zamanları. Saat: {clock}.",
    "chart.games_tracked": "Takip sırasında oynanan oyunlar", "chart.games_recent": "Son iki hafta (Steam'e göre)",
    "chart.games_all": "Tüm zamanların en çok oynananları",
    "chart.sessions": "Oyun oturumu süreleri", "chart.sessions_sub": "Takip edilen her oyun oturumunun ne kadar sürdüğü",
    "chart.clients": "Nereden ve nasıl çevrimiçi", "chart.clients_sub": "Steam istemcisine ve duruma göre çevrimiçi saatler",
    "chart.clients_device": "İstemciye göre", "chart.clients_state": "Duruma göre",
    "chart.playtime": "Steam'in bildirdiği oynama süresi", "chart.playtime_sub": "Kütüphanedeki toplam oynama süresinin günlük artışı",

    "legend.in_game": "Oyunda", "legend.online_other": "Çevrimiçi, oyunda değil", "legend.total_online": "Toplam çevrimiçi",
    "legend.online_share": "Çevrimiçi", "legend.less": "Az", "legend.more": "çok", "legend.not_observed": "Gözlenmedi",
    "legend.events": "Zaman damgası", "legend.sessions": "Oyun oturumları", "legend.played": "Oynanan", "legend.active": "Aktif",
    "legend.idle": "Uzakta ya da uykuda",

    "tbl.date": "Tarih", "tbl.observed": "Gözlenen", "tbl.first_online": "İlk çevrimiçi", "tbl.last_online": "Son çevrimiçi",
    "tbl.hour": "Saat", "tbl.day": "Gün", "tbl.game": "Oyun", "tbl.hours": "Saat", "tbl.length": "Süre", "tbl.part": "Bölüm",
    "tbl.player": "Profil", "tbl.top_game": "En çok oynanan", "tbl.timezone": "Saat dilimi (tahmini)",
    "fig.table": "Tablo", "fig.chart": "Grafik",

    "conf.high": "Yüksek güven", "conf.medium": "Orta güven", "conf.low": "Düşük güven", "conf.none": "Tahmin yok",
    "conf.high.hint": "Belirgin bir günlük düzen var; profildeki konum ya da arkadaşlarının çoğunun bulunduğu ülke bunu doğruluyor.",
    "conf.medium.hint": "Olası, ama farklı bir uyku düzeni de bu veriye uyabilir.",
    "conf.low.hint": "Kaba bir tahmin. Daha fazla veri gerekiyor.", "conf.none.hint": "Tahmin için yeterli veri yok.",

    "tz.title": "Saat dilimi tahmini",
    "tz.sub": "Ne zaman çevrimiçi olduğuna bakılarak çıkarıldı. Geceleri aktif olan ya da vardiyalı çalışan biri kaymış görünür; bunu bir tahmin olarak okuyun.",
    "tz.none": "Henüz yeterli veri yok. Tahmin için yaklaşık üç günlük takip ya da herkese açık başarım geçmişi gerekir.",
    "tz.range": "olası aralık {r}",
    "tz.basis_match": "Etkinliği, profilindeki konum olan {country} için normal bir güne uyuyor.",
    "tz.basis_near": "Yalnızca etkinliğe bakılırsa {a} çıkıyor. Profilindeki konum ({country}) {c} kullandığı için o gösteriliyor.",
    "tz.basis_mismatch": "Etkinliği {country} saatine ({zones}) uymuyor. Profildeki konum güncel olmayabilir ya da alışılmadık saatlerde aktif olabilir.",
    "tz.basis_only": "Yalnızca etkinliğe dayanıyor; profilde ülke bilgisi yok.",
    "tz.dist": "Her UTC farkının olasılığı", "tz.fit": "Onun günü ve tipik bir günlük düzen",
    "tz.fit_observed": "Onun etkinliği", "tz.fit_typical": "Tipik gün",
    "tz.probability": "Olasılık", "tz.offset": "UTC farkı", "tz.local": "onun saati",
    "tz.source": "Kanıt", "tz.samples": "Miktar", "tz.points_to": "İşaret ettiği", "tz.stability": "Tutarlılık",
    "tz.src.presence": "Çevrimiçi olma", "tz.src.achievements": "Başarım açma", "tz.src.last_played": "Son oynama zamanları",
    "tz.unit.presence": "gün", "tz.unit.achievements": "başarım", "tz.unit.last_played": "oyun",
    "tz.not_used": "kullanılmadı: {why}", "tz.reason_few": "veri çok az", "tz.reason_flat": "belirgin bir günlük ritim yok",
    "tz.reason_coverage": "günün yeterince saati gözlenmedi", "tz.reason_none": "veri yok",
    "tz.same_clock": "Şu anda aynı saati yaşayan yerler",
    "tz.caveat": "Gece kuşları, vardiyalı çalışanlar ve tatildekiler bu düzeni kaydırır. Bunu kesin kanıt değil, bir ipucu olarak kullanın.",

    "lookup.title": "Profil sorgula", "lookup.sub": "Herhangi bir herkese açık Steam profili için takibe almadan tek seferlik rapor.",
    "lookup.label": "Steam profili", "lookup.placeholder": "Profil bağlantısı, özel ad ya da SteamID", "lookup.button": "Sorgula",
    "lookup.working": "Steam'den veriler toplanıyor…", "lookup.track": "Bu profili takip et",

    "compare.title": "Karşılaştır", "compare.sub": "Takip edilen profiller yan yana", "compare.period": "Dönem", "compare.days": "{n} gün",
    "compare.online_chart": "Günlük çevrimiçi", "compare.online_chart_sub": "Son {n} günün ortalaması",
    "compare.rhythm": "Günlük ritim",
    "compare.rhythm_hint": "Saatlere göre çevrimiçi olma oranı, hepsi sizin saatinize göre; böylece herkesin genelde ne zaman çevrimiçi olduğu görülür.",
    "compare.rhythm_sub": "Sizin saatiniz ({tz})",
    "compare.most": "En çok çevrimiçi olan {name}: günde {d}.", "compare.least": "En az çevrimiçi olan {name}: günde {d}.",
    "compare.overlap": "Çoğunu çevrimiçi bulmak için en iyi saatler: sizin saatinizle {window} ({tz}); bu saatlerde genelde {total} profilden {n} tanesi çevrimiçi.",
    "compare.overlap_all": "{total} profilin hepsini çevrimiçi bulmak için en iyi saatler: sizin saatinizle {window} ({tz}).",
    "compare.overlap_none": "Her zamanki çevrimiçi saatleri neredeyse hiç örtüşmüyor.",
    "compare.zones": "{n} farklı saat dilimine dağılmış durumdalar: {list}.",

    "history.title": "Geçmiş", "history.sub": "Kaydedilen her şey, en yeniden en eskiye", "history.profile": "Profil",
    "history.all_profiles": "Tüm profiller", "history.period": "Dönem", "history.kinds": "Olay türleri",
    "history.empty": "Bu filtrelerle kayıt bulunamadı.", "history.more": "Daha eski olayları göster",
    "history.since.24h": "Son 24 saat", "history.since.7d": "Son 7 gün", "history.since.30d": "Son 30 gün",
    "history.since.90d": "Son 90 gün", "history.since.all": "Tümü",

    "kind.play": "Oyuna başladı", "kind.stop": "Oyunu bıraktı", "kind.status": "Durum", "kind.profile": "Profil",
    "kind.bans": "Yasaklar", "kind.level": "Seviye", "kind.friends": "Arkadaşlar", "kind.library": "Kütüphane",
    "kind.playtime": "Steam oynama süresi", "kind.achievements": "Başarımlar", "kind.new": "Takip", "kind.alert": "Uyarı",
    "kind.error": "Hata", "kind.info": "Bilgi",

    "event.play": "{game} oynamaya başladı", "event.play_already": "zaten {game} oynuyordu",
    "event.stop": "{game} oynamayı bıraktı ({d} oynadı)", "event.status": "{old} → {new}", "event.new": "takibe alındı",
    "event.alert": "“{rule}” kuralına uydu",

    "notify.status": "Durum değişiklikleri", "notify.game": "Oyuna başlama ve oyunu bırakma", "notify.profile": "Profil değişiklikleri",
    "notify.bans": "Yasaklar", "notify.level": "Seviye atlama", "notify.friends": "Arkadaş listesi", "notify.library": "Kütüphane",
    "notify.achievements": "Başarımlar", "notify.alert": "Uyarı kuralları",

    "settings.title": "Ayarlar", "settings.sub": "Buradaki her şey ayar dosyanıza kaydedilir.",
    "settings.save": "Değişiklikleri kaydet", "settings.saved": "Ayarlar kaydedildi", "settings.unsaved": "Kaydedilmemiş değişiklikler var",
    "settings.discard": "Vazgeç", "overview.feed_all": "Tümünü Geçmiş'te gör",
    "settings.save_first": "Önce değişiklikleri kaydedin, sonra test gönderin.",
    "settings.api_key": "Steam Web API anahtarı",
    "settings.api_key_lead": "Steam'e yapılan her istek için gerekir. Bu bilgisayardaki ayar dosyasında kalır.",
    "settings.current_key": "Mevcut anahtar", "settings.no_key": "Henüz anahtar yok. Anahtar olmadan takip başlayamaz.",
    "settings.key_env": "STEAM_API_KEY ortam değişkeninden", "settings.key_file": "ayar dosyasında saklanıyor",
    "settings.remove_key": "Anahtarı kaldır", "settings.remove_key_confirm": "API anahtarı kaldırılsın mı? Yeniden ekleyene kadar takip durur.",
    "settings.replace_key": "Anahtarı değiştir", "settings.new_key": "Yeni anahtar", "settings.enter_key": "Anahtar",
    "settings.key_where": "Buradan alabilirsiniz:", "settings.key_saved": "API anahtarı kaydedildi",
    "settings.profiles": "Takip edilen profiller",
    "settings.profiles_lead": "Bir profili kaldırmak takibi durdurur. İsterseniz kayıtlı geçmişini de silebilirsiniz.",
    "settings.tracking": "Takip", "settings.tracking_lead": "Steam'in ne sıklıkla kontrol edildiği ve nelerin toplandığı.",
    "settings.poll": "Kontrol aralığı",
    "settings.poll_desc": "Her kontrol 100 profile kadar tek bir API çağrısıdır. Steam günde 100.000 çağrıya izin verir.",
    "settings.deep": "Ayrıntıları yenileme aralığı", "settings.deep_desc": "Yasaklar, seviye, arkadaşlar, kütüphane ve başarımlar. 0 bunu kapatır.",
    "settings.collect": "Toplanacaklar", "settings.collect_desc": "Analizde kullanılan ek veriler.",
    "settings.ach_games": "Başarım taraması",
    "settings.ach_games_desc": "Açılma zamanları için taranacak, son oynanan oyun sayısı. Çevrimiçi olma verisinden sonra en güçlü saat dilimi kanıtıdır.",
    "settings.profile_changes": "Profil değişikliklerini kaydet", "settings.profile_changes_desc": "İsim, profil resmi, ülke ve diğer herkese açık alanlar.",
    "settings.autostart": "Takibi otomatik başlat",
    "settings.autostart_desc": "Steam Tracker açıldığında, anahtar ve en az bir profil varsa.",
    "collect.bans": "Yasaklar", "collect.level": "Seviye ve rozetler", "collect.friends": "Arkadaş listesi",
    "collect.library": "Kütüphane ve oynama süresi", "collect.achievements": "Başarım açılma zamanları",
    "unit.seconds": "saniye", "unit.minutes": "dakika", "unit.games": "oyun",
    "settings.display": "Görünüm", "settings.language": "Dil", "lang.auto": "Tarayıcıya göre",
    "settings.theme": "Tema", "settings.theme_desc": "Bu tarayıcıya kaydedilir.",
    "theme.system": "Sisteme göre", "theme.light": "Açık", "theme.dark": "Koyu",
    "settings.display_tz": "Saat diliminiz", "settings.display_tz_desc": "“Sizin saatiniz” olarak gösterilen her şey için kullanılır; komut satırında da.",
    "settings.tz_local": "Bu bilgisayarın saat dilimi",
    "settings.notifications": "Bildirimler", "settings.notifications_lead": "Olayları Discord'a, Telegram'a ya da herhangi bir webhook'a gönderin.",
    "settings.no_channels": "Henüz kanal yok.", "settings.add_channel": "Kanal ekle",
    "settings.discord_desc": "Kanalın webhook bağlantısını yapıştırın (Sunucu ayarları → Entegrasyonlar → Webhook'lar).",
    "settings.telegram_desc": "@BotFather ile bir bot oluşturun, ardından mesajların gideceği sohbet kimliğini ekleyin.",
    "settings.webhook_desc": "Her olay için JSON içeren bir POST isteği alır.",
    "settings.discord_url": "Webhook bağlantısı", "settings.discord_name": "Bot adı", "settings.telegram_token": "Bot anahtarı",
    "settings.telegram_chat": "Sohbet kimliği", "settings.webhook_url": "Adres", "settings.enabled": "Açık",
    "settings.test": "Test gönder", "settings.test_ok": "Test gönderildi", "settings.remove": "Kaldır",
    "settings.notify_events": "Gönderilecek olaylar", "settings.notify_events_desc": "Tüm kanallar için geçerlidir.",
    "settings.alerts": "Uyarı kuralları",
    "settings.alerts_lead": "Belirli bir şey olduğunda uyarı oluşturun; örneğin bir profil gece geç saatte oyuna girdiğinde.",
    "settings.add_alert": "Kural ekle", "settings.new_alert": "Yeni kural", "settings.alert_name": "Kural adı",
    "settings.alert_when": "Ne zaman", "settings.alert_game": "oyuna başladığında", "settings.alert_status": "durumu değiştiğinde",
    "settings.alert_who": "Profil", "settings.alert_game_ph": "Oyun adı şunu içeriyorsa (isteğe bağlı)",
    "settings.alert_between": "Yalnızca şu saatler arasında", "settings.alert_from": "Başlangıç saati", "settings.alert_to": "Bitiş saati",
    "settings.alert_local": "sizin saatiniz",
    "settings.data": "Veriler ve uygulama", "settings.export": "Tümünü dışa aktar",
    "settings.export_desc": "Takip edilen tüm veriler; zip içinde CSV dosyaları ya da tek bir JSON dosyası olarak.",
    "settings.files": "Dosyalar", "settings.config_file": "Ayar dosyası", "settings.database": "Veritabanı",
    "settings.web": "Web adresi",
    "settings.web_desc": "Steam Tracker yeniden başlatıldığında geçerli olur. Başka bir cihazın erişmesi gerekmiyorsa 127.0.0.1 olarak bırakın.",
    "settings.host": "Sunucu", "settings.open_browser": "Açılışta tarayıcıyı aç",
    "settings.advanced": "Gelişmiş", "settings.advanced_lead": "Buradaki değişiklikler Steam Tracker yeniden başlatıldığında geçerli olur.",
    "settings.database_desc": "Göreli yollar ayar dosyasının bulunduğu klasöre göredir. Mevcut veritabanı taşınmaz.",
    "settings.log_level": "Günlük ayrıntısı", "settings.log_level_desc": "tracker.log dosyasına ne kadar ayrıntı yazılacağı. Bir sorunu bildirirken DEBUG işe yarar.",
    "settings.no_tzdata": "Bu sistemde adlandırılmış saat dilimleri yok. Kullanmak için tzdata paketini kurun (pip install tzdata).",

    // v3.2
    "kind.together": "Birlikte oynama", "kind.hidden": "Çevrimdışı görünürken oynama", "kind.gap": "Takip yok",
    "event.together": "{name} ile birlikte {game} oynamaya başladı (aynı {basis})",
    "event.hidden": "çevrimdışı görünürken {game} oynadı, yaklaşık {d}",
    "event.gap_stopped": "Araç {d} boyunca çalışmadı. Bu süre çevrimdışı değil, bilinmiyor olarak tutuldu.",
    "event.gap_paused": "Takip {d} boyunca durakladı (bilgisayar uykuda mıydı?). Bu süre çevrimdışı değil, bilinmiyor olarak tutuldu.",
    "event.gap_unreachable": "Steam'e {d} boyunca ulaşılamadı. Bu süre çevrimdışı değil, bilinmiyor olarak tutuldu.",
    "event.gap_unknown": "{d} boyunca veri yok. Bu süre çevrimdışı değil, bilinmiyor olarak tutuldu.",
    "basis.lobby": "lobi", "basis.server": "sunucu",
    "notify.together": "Birlikte oynama", "notify.hidden": "Çevrimdışı görünürken oynama",
    "tile.together": "{names} ile birlikte oynuyor", "tile.hidden": "Çevrimdışı görünürken {game} oynadı, {ago}",
    "tile.hidden_today": "{d} kadarı çevrimdışı görünürken",
    "kpi.hidden": "Çevrimdışı görünürken", "kpi.hidden_sub": "oynadı, aktif süreye sayıldı",
    "kpi.untracked": "Takip edilmeyen", "kpi.untracked_sub": "bilinmiyor, asla çevrimdışı sayılmaz",
    "chart.strips": "Gün gün", "chart.strips_sub": "Son {n} günün her anı, o andaki durumuyla. Saat: {clock}.",
    "chart.strips_foot": "Çevrimdışı görünürken oynama, kütüphanedeki oynama süresi ve başarım saatlerinden tahmin edilir; başlangıcı ve bitişi yaklaşıktır. Boş alan henüz veri olmadığını gösterir.",
    "legend.offline": "Çevrimdışı", "legend.hidden": "Çevrimdışı görünürken oynadı (tahmini)", "legend.untracked": "Takip yok (bilinmiyor)",
    "legend.hidden_short": "Çevrimdışı görünürken",
    "strip.game": "Oyunda", "strip.online": "Çevrimiçi", "strip.idle": "Uzakta ya da uykuda", "strip.offline": "Çevrimdışı",
    "strip.hidden": "Çevrimdışı görünürken oynadı", "strip.untracked": "Takip yok", "strip.estimated": "kütüphane oynama süresinden tahmin",
    "reason.stopped": "Araç çalışmıyordu", "reason.paused": "Takip durakladı (bilgisayar uykuda mıydı?)",
    "reason.unreachable": "Steam'e ulaşılamadı", "reason.unknown": "Bu süre için veri yok",
    "chart.untracked_part": "takip yok", "rhythm.open_start": "öncesinde araç kapalıydı: daha erken gelmiş olabilir",
    "rhythm.open_end": "sonrasında araç kapalıydı: daha geç çıkmış olabilir",
    "rhythm.legend_open": "Noktalı uç: araç orada kapalıydı", "rhythm.legend_gap": "Takip yok",
    "chart.together": "Birlikte oynadıkları", "chart.together_sub": "Bu dönemde takip edilen diğer profillerle",
    "together.confirmed": "Aynı lobi ya da sunucu", "together.likely": "Arkadaş, aynı oyunda",
    "together.sessions": "{n} oturum, sonuncusu {ago}", "together.sessions_one": "1 oturum, {ago}", "together.mostly": "çoğunlukla {game}",
    "together.now": "{n} oturum, şu an birlikte oynuyorlar", "rhythm.live": "hâlâ çevrimiçi",
    "together.foot": "Aynı lobi ya da sunucu: Steam ikisini aynı anda orada gösterdi. Arkadaş, aynı oyunda: iki arkadaş en az 20 dakika aynı anda aynı oyunu oynadı.",
    "chart.friends": "Arkadaşlarının ülkeleri", "chart.friends_sub": "Bakılan {total} arkadaştan {n} tanesi profilinde ülke gösteriyor",
    "chart.friends_foot": "Yalnızca bu toplamlar saklanır; tek tek arkadaşlar hakkında hiçbir şey kaydedilmez.", "friends.other": "Diğer ülkeler",
    "tz.src.friends": "Arkadaşlık saatleri", "tz.unit.friends": "arkadaşlık",
    "tz.checks": "Çapraz kontroller", "tz.check_profile": "Profildeki konum", "tz.check_friends": "Arkadaşlarının çoğu",
    "tz.check_friends_val": "{country}, arkadaşların {share} kadarı", "tz.check_yes": "uyuyor", "tz.check_no": "uymuyor", "tz.check_unset": "belirtilmemiş",
    "tz.basis_friends": "Etkinliği, arkadaşlarının çoğunun bulunduğu yere uyuyor: {country} (ülkesi görünen arkadaşların {share} kadarı).",
    "facts.friend_countries": "Arkadaş ülkeleri", "facts.friend_countries_val": "{share} {country} (ülkesi görünen {n} kişi)",
    "facts.hidden": "Çevrimdışı görünürken oynama", "facts.untracked": "Takip edilmeyen",
    "compare.hidden": "Çevrimdışı görünürken", "compare.together": "Kim kiminle oynuyor",
    "compare.together_sub": "Aynı lobide ya da sunucuda görülen takip edilen profiller ya da aynı anda aynı oyunu oynayan arkadaşlar",
    "compare.together_none": "Bu dönemde takip edilen iki profil birlikte oynamadı.",
    "collect.friend_countries": "Arkadaşların ülkeleri (yalnızca toplamlar)",
    "settings.friend_countries_desc": "Günde bir kez, arkadaşlardan kaçının hangi ülkeyi gösterdiğini sayar; saat dilimini doğrulamak için. Yalnızca toplamlar saklanır.",
    "settings.hidden_note": "Çevrimdışı görünürken oynama, kütüphanedeki oynama süresi profilin çevrimdışı göründüğü saatlerle karşılaştırılarak bulunur. Kütüphanenin toplanması gerekir.",

    // v3.3
    "event.playtime": "Steam, {game} için {d} daha oynama süresi saydı",
    "kpi.usual": "Genelde çevrimiçi", "kpi.usual_sub": "ilk ve son çevrimiçi, {clock}", "kpi.timezone": "Saat dilimi tahmini",
    "clock.theirs_short": "onun saatiyle", "clock.yours_short": "sizin saatinizle",
    "tile.today_first": "Bugün {d} çevrimiçi, ilk giriş {t}", "tile.today_already": "Bugün {d} çevrimiçi, {t} saatinde zaten çevrimiçiydi",
    "games.off": "En çok oynanan oyunlar, oyun oturumları ve kütüphane gibi oyun ayrıntıları gizli.", "games.off_link": "Ayarlardan açabilirsiniz",
    "compare.foot": "Aktif günler: en az 12 saat takip edilen günlerden en az 10 dk çevrimiçi olunanlar. Genelde çevrimiçi: ilk ve son çevrimiçi olma saatlerinin ortancası; saat dilimi tahmini varsa onun saatiyle, yoksa sizin saatinizle.",
    "settings.show_games": "Oyun ayrıntıları",
    "settings.show_games_desc": "En çok oynanan oyunlar, oyun oturumları, kütüphane, başarımlar, Steam seviyesi ve Steam'in bildirdiği oynama süresi. Varsayılan olarak kapalı; raporlar günlük aktiviteyle başlar.",
    "chart.games_section": "Oyun ayrıntıları", "chart.games_section_sub": "Ayarlarda oyun ayrıntıları açık olduğu için gösteriliyor.",
  };

  const DICTS = { en: EN, tr: TR };

  const I18N = {
    lang: "en",
    tz: undefined,

    setPreference(pref) {
      let lang = pref;
      if (!lang || lang === "auto") {
        const nav = (navigator.languages && navigator.languages[0]) || navigator.language || "en";
        lang = nav.toLowerCase().startsWith("tr") ? "tr" : "en";
      }
      this.lang = DICTS[lang] ? lang : "en";
      cache.clear();
    },

    setTimeZone(name) {
      this.tz = undefined;
      if (name && name !== "local") {
        try { new Intl.DateTimeFormat("en", { timeZone: name }); this.tz = name; } catch (e) { /* unknown zone: browser default */ }
      }
      cache.clear();
    },

    has(key) { return Object.prototype.hasOwnProperty.call(DICTS[this.lang], key); },

    raw(key, params) {
      const dict = DICTS[this.lang];
      if (params && params.n === 1 && dict[key + "_one"] !== undefined) return dict[key + "_one"];
      if (dict[key] !== undefined) return dict[key];
      if (params && params.n === 1 && EN[key + "_one"] !== undefined) return EN[key + "_one"];
      return EN[key] !== undefined ? EN[key] : key;
    },

    t(key, params) {
      return this.raw(key, params).replace(/\{(\w+)\}/g, (m, name) => (params && params[name] !== undefined && params[name] !== null ? String(params[name]) : m));
    },

    /* Template split into literal strings and {value} objects, so callers can emphasise values. */
    tpl(key, params) {
      const out = [];
      const text = this.raw(key, params);
      let last = 0;
      text.replace(/\{(\w+)\}/g, (m, name, at) => {
        if (at > last) out.push(text.slice(last, at));
        out.push({ name, value: params && params[name] !== undefined ? String(params[name]) : m });
        last = at + m.length;
        return m;
      });
      if (last < text.length) out.push(text.slice(last));
      return out;
    },

    weekdaysShort() { return weekdays("short"); },
    weekdaysLong() { return weekdays("long"); },
  };

  // ------------------------------------------------------------------ Intl helpers
  const cache = new Map();
  function dtf(opts) {
    const key = "d" + JSON.stringify(opts);
    if (!cache.has(key)) {
      const o = Object.assign({}, opts);
      if (!o.timeZone && I18N.tz) o.timeZone = I18N.tz;
      cache.set(key, new Intl.DateTimeFormat(I18N.lang, o));
    }
    return cache.get(key);
  }
  function nf(opts) {
    const key = "n" + JSON.stringify(opts);
    if (!cache.has(key)) cache.set(key, new Intl.NumberFormat(I18N.lang, opts));
    return cache.get(key);
  }
  function rtf() {
    if (!cache.has("rtf")) cache.set("rtf", new Intl.RelativeTimeFormat(I18N.lang, { numeric: "auto" }));
    return cache.get("rtf");
  }
  function weekdays(style) {
    const f = dtf({ weekday: style, timeZone: "UTC" });
    return Array.from({ length: 7 }, (_, i) => f.format(new Date(Date.UTC(2024, 0, 1 + i)))); // 2024-01-01 was a Monday
  }
  function isoDate(value) {
    if (typeof value === "string") {
      const [y, m, d] = value.split("-").map(Number);
      return { date: new Date(Date.UTC(y, m - 1, d)), utc: true };
    }
    return { date: new Date(value * 1000), utc: false };
  }
  function thisYear(date, utc) {
    const now = new Date();
    return utc ? date.getUTCFullYear() === now.getUTCFullYear() : dtf({ year: "numeric" }).format(date) === dtf({ year: "numeric" }).format(now);
  }

  const UNITS = {
    en: { d: "d", h: "h", m: "m", s: "s", sep: "" },
    tr: { d: "gün", h: "sa", m: "dk", s: "sn", sep: "\u00a0" },
  };

  const F = {
    num(v, digits = 0) {
      if (v === null || v === undefined || Number.isNaN(v)) return "–";
      return nf({ maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(v);
    },
    pct(v, digits = 0) {
      if (v === null || v === undefined || Number.isNaN(v)) return "–";
      return nf({ style: "percent", maximumFractionDigits: digits }).format(v);
    },
    duration(seconds) {
      if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "–";
      const u = UNITS[I18N.lang] || UNITS.en;
      const part = (n, unit) => `${n}${u.sep}${u[unit]}`;
      let s = Math.max(0, Math.round(seconds));
      const d = Math.floor(s / 86400); s -= d * 86400;
      const h = Math.floor(s / 3600); s -= h * 3600;
      const m = Math.floor(s / 60); s -= m * 60;
      if (d) return `${part(d, "d")} ${part(h, "h")}`;
      if (h) return `${part(h, "h")} ${part(String(m).padStart(2, "0"), "m")}`;
      if (m) return part(m, "m");
      return part(s, "s");
    },
    hoursShort(hours) {
      if (hours === null || hours === undefined || Number.isNaN(hours)) return "–";
      const v = Math.abs(hours) >= 10 ? Math.round(hours) : Math.round(hours * 10) / 10;
      return I18N.lang === "tr" ? `${F.num(v, 1)}\u00a0sa` : `${F.num(v, 1)}h`;
    },
    hhmm(hour) {
      if (hour === null || hour === undefined || Number.isNaN(hour)) return "–";
      const total = ((Math.round(hour * 60) % 1440) + 1440) % 1440;
      return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
    },
    offset(hours) {
      if (hours === null || hours === undefined) return "UTC?";
      const sign = hours >= 0 ? "+" : "-";
      const total = Math.round(Math.abs(hours) * 60);
      const h = Math.floor(total / 60), m = total % 60;
      return m ? `UTC${sign}${h}:${String(m).padStart(2, "0")}` : `UTC${sign}${h}`;
    },
    time(ts) { return dtf({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(ts * 1000)); },
    /* time for today, short date + time otherwise */
    when(ts, now) {
      if (F.dayKey(ts) === F.dayKey(now || Date.now() / 1000)) return F.time(ts);
      return dtf({ month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(ts * 1000));
    },
    dateTime(ts) {
      return dtf({ year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(ts * 1000));
    },
    dateShort(ts) { return dtf({ year: "numeric", month: "short", day: "numeric" }).format(new Date(ts * 1000)); },
    dayShort(value) {
      const { date, utc } = isoDate(value);
      return dtf(utc ? { month: "short", day: "numeric", timeZone: "UTC" } : { month: "short", day: "numeric" }).format(date);
    },
    dayLong(value) {
      const { date, utc } = isoDate(value);
      const opts = { weekday: "short", month: "short", day: "numeric" };
      if (!thisYear(date, utc)) opts.year = "numeric";
      if (utc) opts.timeZone = "UTC";
      return dtf(opts).format(date);
    },
    dayHeading(ts) {
      const { date } = isoDate(ts);
      const opts = { weekday: "long", month: "long", day: "numeric" };
      if (!thisYear(date, false)) opts.year = "numeric";
      return dtf(opts).format(date);
    },
    dayKey(ts) {
      const parts = dtf({ year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(ts * 1000));
      const get = (t) => (parts.find((p) => p.type === t) || {}).value;
      return `${get("year")}-${get("month")}-${get("day")}`;
    },
    ago(ts, now) {
      if (!ts) return "–";
      const diff = ts - (now || Date.now() / 1000);
      const abs = Math.abs(diff);
      const f = rtf();
      if (abs < 45) return f.format(0, "second");
      if (abs < 3600) return f.format(Math.round(diff / 60), "minute");
      if (abs < 86400) return f.format(Math.round(diff / 3600), "hour");
      if (abs < 86400 * 30) return f.format(Math.round(diff / 86400), "day");
      if (abs < 86400 * 365) return f.format(Math.round(diff / (86400 * 30.44)), "month");
      return f.format(Math.round(diff / (86400 * 365.25)), "year");
    },
    age(ts) {
      const days = (Date.now() / 1000 - ts) / 86400;
      const unit = days >= 365.25 ? ["year", Math.floor(days / 365.25)] : days >= 30.44 ? ["month", Math.floor(days / 30.44)] : ["day", Math.floor(days)];
      return nf({ style: "unit", unit: unit[0], unitDisplay: "long", maximumFractionDigits: 0 }).format(unit[1]);
    },
  };
  I18N.fmt = F;

  // ------------------------------------------------------------------ event texts
  /* The tracker stores event texts in English. These rules turn the known templates into
     sentences for the feed and translate them for Turkish; anything unknown passes through. */
  const STATE_WORDS = { Offline: "offline", Online: "online", Busy: "busy", Away: "away", Snooze: "snooze", "Looking to trade": "trade", "Looking to play": "lfg" };
  const FIELD_TR = { Name: "İsim", "Real name": "Gerçek ad", Avatar: "Profil resmi", "Profile URL": "Profil adresi", Country: "Ülke",
    Region: "Bölge", City: "Şehir", "Primary group": "Ana grup", Visibility: "Görünürlük" };
  const stateWord = (w) => (STATE_WORDS[w] ? I18N.t(`state.${STATE_WORDS[w]}`) : w);
  function durText(en) {
    const m = String(en).trim().match(/^(?:(\d+)d)?\s*(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?$/);
    if (!m || !en.trim()) return en;
    const [, d, h, mi, s] = m.map((x) => (x === undefined ? 0 : Number(x)));
    return F.duration(d * 86400 + h * 3600 + mi * 60 + s);
  }
  const econ = (v) => (I18N.has(`economy.${v}`) ? I18N.t(`economy.${v}`) : v);
  const vis = (v) => (I18N.has(`visibility.${v}`) ? I18N.t(`visibility.${v}`) : v);

  const TR_RULES = [
    [/^Level (\d+) → (\d+)$/, (m) => `Seviye ${m[1]} → ${m[2]}`],
    [/^Friend list is now (public|private)$/, (m) => `Arkadaş listesi artık ${m[1] === "public" ? "herkese açık" : "gizli"}`],
    [/^Added friend (.+)$/, (m) => `Arkadaş ekledi: ${m[1]}`],
    [/^Removed friend (.+)$/, (m) => `Arkadaşlıktan çıkardı: ${m[1]}`],
    [/^…and (\d+) more friend changes$/, (m) => `…ve ${m[1]} arkadaş değişikliği daha`],
    [/^Game details are now (public|private)$/, (m) => `Oyun ayrıntıları artık ${m[1] === "public" ? "herkese açık" : "gizli"}`],
    [/^Added to library: (.+?)(?: \(\+(\d+) more\))?$/, (m) => `Kütüphaneye eklendi: ${m[1]}${m[2] ? ` (+${m[2]} oyun daha)` : ""}`],
    [/^Unlocked “(.+)” in (.+)$/, (m) => `${m[2]}: “${m[1]}” başarımını açtı`],
    [/^Unlocked (\d+) achievements in (.+)$/, (m) => `${m[2]}: ${m[1]} başarım açtı`],
    [/^VAC ban recorded \(total (\d+)\)$/, (m) => `VAC yasağı kaydedildi (toplam ${m[1]})`],
    [/^VAC ban no longer listed$/, () => "VAC yasağı artık listelenmiyor"],
    [/^Game ban recorded \(total (\d+)\)$/, (m) => `Oyun yasağı kaydedildi (toplam ${m[1]})`],
    [/^Community ban$/, () => "Topluluk yasağı"],
    [/^Community ban lifted$/, () => "Topluluk yasağı kaldırıldı"],
    [/^Trade status: (.+) → (.+)$/, (m) => `Takas durumu: ${econ(m[1])} → ${econ(m[2])}`],
    [/^Changed avatar$/, () => "Profil resmini değiştirdi"],
    [/^(.+?) set to “(.*)”$/, (m) => `${FIELD_TR[m[1]] || m[1]}: “${vis(m[2])}” olarak ayarlandı`],
    [/^(.+?) removed \(was “(.*)”\)$/, (m) => `${FIELD_TR[m[1]] || m[1]} kaldırıldı (önceki: “${vis(m[2])}”)`],
    [/^(.+?): “(.*)” → “(.*)”$/, (m) => `${FIELD_TR[m[1]] || m[1]}: “${vis(m[2])}” → “${vis(m[3])}”`],
    [/^Steam API unavailable: (.*)$/, (m) => `Steam API'ye ulaşılamıyor: ${m[1]}`],
    [/^Profile not returned by Steam \(deleted or invalid ID\)$/, () => "Steam bu profili döndürmedi (silinmiş ya da geçersiz kimlik)"],
    [/^Poll failed: (.*)$/, (m) => `Kontrol başarısız: ${m[1]}`],
    [/^Steam API reachable again$/, () => "Steam API'ye yeniden ulaşılabiliyor"],
  ];

  I18N.eventText = function (kind, text, data) {
    text = text || "";
    data = data || {};
    let m;
    if (kind === "gap" && data.end > data.start) {
      const key = `event.gap_${data.reason || "unknown"}`;
      return I18N.t(I18N.has(key) ? key : "event.gap_unknown", { d: F.duration(data.end - data.start) });
    }
    if (kind === "together" && data.with_name) {
      const basis = I18N.has(`basis.${data.basis}`) ? I18N.t(`basis.${data.basis}`) : data.basis || "";
      return I18N.t("event.together", { game: data.game || "", name: data.with_name, basis });
    }
    if (kind === "hidden" && data.end > data.start) {
      return I18N.t("event.hidden", { game: data.game || "", d: F.duration(data.end - data.start) });
    }
    if (kind === "play") {
      if ((m = text.match(/^(.*) \(already playing\)$/))) return I18N.t("event.play_already", { game: m[1] });
      return I18N.t("event.play", { game: text });
    }
    if (kind === "stop" && (m = text.match(/^(.*) · ([^·]+)$/))) return I18N.t("event.stop", { game: m[1], d: durText(m[2]) });
    if (kind === "playtime" && (m = text.match(/^(?:Steam playtime )?\+(.+?) in (.+)$/))) {
      return I18N.t("event.playtime", { d: data.minutes ? F.duration(data.minutes * 60) : durText(m[1]), game: data.game || m[2] });
    }
    if (kind === "status" && (m = text.match(/^(.+) → (.+)$/))) return I18N.t("event.status", { old: stateWord(m[1]), new: stateWord(m[2]) });
    if (kind === "new") return I18N.t("event.new");
    if (kind === "alert" && (m = text.match(/^Rule “(.*)” matched$/))) return I18N.t("event.alert", { rule: m[1] });
    if (I18N.lang !== "tr") return text;
    for (const [re, fn] of TR_RULES) {
      if ((m = text.match(re))) return fn(m);
    }
    return text;
  };

  window.I18N = I18N;
})();

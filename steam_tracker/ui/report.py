"""Rendering for `steam-tracker report` (alias: lookup)."""
from __future__ import annotations

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from .. import fmt
from ..analysis import geo
from ..analysis.activity import daily_windows, typical_day
from ..analysis.hidden import HIDDEN_CLIENT
from ..analysis.timezone import TimezoneEstimate
from ..collectors import bans_clean
from ..models import CLIENT_LABELS, VISIBILITY_LABELS
from ..report import ReportData
from ..steamid import to_steam2, to_steam3
from ..timeline import GAME_KINDS, TimelineItem
from .theme import DASH, DOT, RING, state_label, state_style, tag_style, tag_text
from .widgets import PlainTable, dash, hbar, heatmap, hour_chart, indent, kv_grid, section

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
CONFIDENCE_STYLE = {"high": "ok", "medium": "accent", "low": "warn", "none": "muted"}


def render_report(r: ReportData, width: int = 100, games: bool = False) -> list[RenderableType]:
    """Daily activity first. Game details (top games, sessions, library, achievements, level)
    only with `games` (the `show_games` setting or `--game-details`)."""
    columns = 2 if width >= 96 else 1
    out: list[RenderableType] = [_title(r, width)]

    out.append(section("Profile"))
    out.append(indent(kv_grid(_profile_rows(r, games), columns=columns)))

    if r.activity or (games and r.sessions):
        note = None
        if r.activity and r.activity.first_seen:
            note = f"{fmt.date(r.activity.first_seen)} → {fmt.date(r.activity.last_seen)}"
        out.append(section("Daily activity", note))
        out.append(indent(kv_grid(_activity_rows(r, games), columns=columns)))

    rhythm = _rhythm(r)
    if rhythm is not None:
        out.append(section("Daily rhythm", r.grid_clock))
        out.append(indent(rhythm))

    if r.timezone is not None:
        out.append(section("Timezone estimate"))
        out.append(indent(_timezone(r.timezone, r)))

    coverage = _coverage(r)
    if coverage is not None:
        out.append(section("Appearing offline & tracking gaps"))
        out.append(indent(coverage))

    if r.partners:
        out.append(section("Plays together with"))
        out.append(indent(_partners(r)))

    detail = _games(r, width) if games else None
    if detail is not None:
        out.append(section("Game details"))
        out.append(indent(detail))

    timeline = [i for i in r.timeline if games or i.kind not in GAME_KINDS]
    if timeline:
        out.append(section("Recent events"))
        out.append(indent(_timeline(timeline, r.now)))

    if r.name_history:
        out.append(section("Name history"))
        grid = PlainTable.grid(padding=(0, 2))
        grid.add_column(style="muted", no_wrap=True)
        grid.add_column()
        for at, old, new in r.name_history:
            grid.add_row(fmt.date(at), Text.assemble((old or DASH, "muted"), "  →  ", (new or DASH, "")))
        out.append(indent(grid))

    footer = Text("\n")
    sources = []
    if r.live:
        sources.append("live Steam Web API")
    if r.tracked or r.presence:
        sources.append("local tracking history")
    footer.append("Data: " + (" + ".join(sources) if sources else "none"), style="muted")
    for err in r.errors[:4]:
        footer.append(f"\nNote: {err}", style="muted")
    if not r.tracked:
        footer.append(
            "\nTip: track this profile (steam-tracker add) to build presence history for a much better estimate.",
            style="muted",
        )
    out.append(footer)
    return out


# --------------------------------------------------------------------------- #
def _title(r: ReportData, width: int) -> RenderableType:
    p = r.player
    head = Text()
    head.append(p.name if p else r.steamid, style="title")
    head.append("   ")
    if p is None:
        head.append(f"{RING} unknown", style="muted")
    elif not p.is_public:
        head.append(f"{RING} Private profile", style="muted")
    else:
        style = state_style(p.state, p.in_game)
        head.append(f"{DOT if p.state.is_online else RING} {state_label(p.state, p.in_game)}", style=style)
        if p.in_game:
            head.append(f" · {p.game_name}")
        elif not p.state.is_online and _last_online(r):
            head.append(f" · last online {fmt.ago(_last_online(r), r.now)}", style="muted")
    lines: list[RenderableType] = [head]
    lines.append(Text(f"{r.steamid} · {to_steam2(r.steamid)} · {to_steam3(r.steamid)}", style="muted"))
    if p is not None:
        lines.append(Text(p.profile_url, style="muted"))
    tags = Text()
    tags.append("tracked" if r.tracked else "not tracked", style="accent" if r.tracked else "muted")
    if r.live:
        tags.append(" · live data", style="muted")
    else:
        when = f", as of {fmt.ago(r.last_seen, r.now)}" if r.last_seen else ""
        tags.append(f" · stored data{when}", style="muted")
    lines.append(tags)
    return Group(*lines)


def _last_online(r: ReportData) -> float | None:
    times = [row.ended_at for row in r.presence if row.state != 0]
    return max(times) if times else None


def _profile_rows(r: ReportData, games: bool = False) -> list[tuple[str, RenderableType | str | None]]:
    p = r.player
    rows: list[tuple[str, RenderableType | str | None]] = []
    if p is not None:
        rows.append(("Visibility", VISIBILITY_LABELS.get(p.visibility, str(p.visibility))))
        country = geo.country_name(p.country)
        region = geo.region_name(p.country, p.region)
        # what the profile says, not a verified location
        rows.append(("Location", f"{country} ({p.country}){', ' + region if region else ''}" if country else None))
        rows.append(("Real name", p.realname))
        if p.created:
            rows.append(("Account age", f"{fmt.account_age(p.created, r.now)} · since {fmt.date(p.created)}"))
        else:
            rows.append(("Account age", None))
    if games:
        if r.level:
            rows.append(("Level", f"{r.level['level']} · {r.level['badges']} badges · {r.level['xp']:,} XP"))
        else:
            rows.append(("Level", None))
    rows.append(("Bans", _bans(r.bans)))
    if r.friends is None:
        rows.append(("Friends", None))
    elif r.friends.get("private"):
        rows.append(("Friends", Text("Private", style="muted")))
    else:
        friends = r.friends.get("friends", {})
        text = Text(f"{len(friends):,}")
        added = sum(1 for e in r.friend_changes if e["data"].get("change") == "added")
        removed = sum(1 for e in r.friend_changes if e["data"].get("change") == "removed")
        if added or removed:
            text.append(f"  (+{added} / −{removed} recently)", style="muted")
        elif friends:
            newest = max(friends.values())
            if newest:
                text.append(f"  newest {fmt.ago(newest, r.now)}", style="muted")
        rows.append(("Friends", text))
    lib = r.library_summary if games else None
    if not games:
        pass  # library, platforms and achievements are game details
    elif r.library and r.library.get("private"):
        rows.append(("Library", Text("Private", style="muted")))
    elif lib:
        text = Text(f"{lib.count:,} games · {fmt.minutes_as_hours(lib.minutes)}")
        text.append(f"  ({lib.played:,} played)", style="muted")
        rows.append(("Library", text))
        if lib.minutes_2weeks:
            rows.append(("Last 2 weeks", f"{fmt.minutes_as_hours(lib.minutes_2weeks)} across {len(lib.recent)} games"))
        if lib.platforms and sum(lib.platforms.values()) > 0:
            total = sum(lib.platforms.values())
            rows.append(("Platforms", " · ".join(f"{k} {v / total:.0%}" for k, v in list(lib.platforms.items())[:3])))
        if lib.last_played:
            rows.append(("Last played", f"{lib.last_played.name} · {fmt.ago(lib.last_played.last_played, r.now)}"))
    else:
        rows.append(("Library", None))
    if games and r.achievements.get("games"):
        a = r.achievements
        rows.append(("Achievements", f"{a['unlocked']:,} in {a['games']} games checked · every achievement in {a['perfect']}"))
    if p is not None and p.last_logoff:
        rows.append(("Last logoff", f"{fmt.ago(p.last_logoff, r.now)} · {fmt.stamp(p.last_logoff, r.now)}"))
    return rows


def _bans(bans: dict | None) -> RenderableType | None:
    if not bans:
        return None
    if bans_clean(bans):
        return Text("None", style="ok")
    parts = []
    if bans["vac_count"]:
        parts.append(f"VAC ×{bans['vac_count']}")
    if bans["game_bans"]:
        parts.append(f"Game ban ×{bans['game_bans']}")
    if bans["community"]:
        parts.append("Community")
    if bans["economy"] not in ("none", ""):
        parts.append(f"Trade: {bans['economy']}")
    text = Text(" · ".join(parts), style="bad")
    if bans.get("days_since_last") and (bans["vac_count"] or bans["game_bans"]):
        text.append(f"  (last {bans['days_since_last']} days ago)", style="muted")
    return text


def _activity_rows(r: ReportData, games: bool = False) -> list[tuple[str, RenderableType | str | None]]:
    rows: list[tuple[str, RenderableType | str | None]] = []
    a = r.activity
    if a and a.observed > 0:
        rows.append(("Tracked", f"{a.days:.1f} days observed · {a.coverage:.0%} of the period"))
        hidden = sum(h.seconds for h in r.hidden)
        online = Text(f"{fmt.hours(a.online)} · {fmt.hours(a.per_day(a.online))}/day")
        if hidden:
            online.append(f" · incl. {fmt.hours(hidden)} while appearing offline", style="muted")
        rows.append(("Online", online))
        usual = typical_day(daily_windows(r.presence, r.grid_offset)) if r.presence else None
        if usual is not None:
            rows.append(("Usually online", f"{_hhmm(usual.first)} – {_hhmm(usual.last)} · {r.grid_clock}"))
        if games:
            rows.append(("In game", f"{fmt.hours(a.in_game)} · {fmt.hours(a.per_day(a.in_game))}/day"))
        rows.append(("Active days", f"{a.active_days} of {max(a.observed_days, a.active_days)} fully tracked"))
        if a.longest_online:
            rows.append(("Longest online", f"{fmt.duration(a.longest_online)} · {fmt.date(a.longest_online_start)}"))
        clients = {k: v for k, v in a.clients.items() if k != HIDDEN_CLIENT}
        if clients:
            total = sum(clients.values())
            rows.append(
                ("Clients", " · ".join(f"{CLIENT_LABELS.get(k, k)} {v / total:.0%}" for k, v in clients.items()))
            )
        if r.grid is not None:
            weekday = r.grid.weekday_hours()
            valid = [(i, v) for i, v in enumerate(weekday) if v is not None]
            if valid:
                best_day = max(valid, key=lambda iv: iv[1])
                rows.append(("Busiest day", f"{WEEKDAY_NAMES[best_day[0]]} · {best_day[1]:.1f} h online"))
        last = _last_online(r)
        rows.append(("Last online", fmt.ago(last, r.now) if last else None))
    s = r.sessions if games else None
    if s and s.count:
        text = Text(f"{s.count:,}")
        if s.complete:
            text.append(f" · median {fmt.duration(s.median)} · avg {fmt.duration(s.mean)}", style="")
        rows.append(("Game sessions", text))
        if s.longest:
            rows.append(("Longest session", f"{fmt.duration(s.longest)} · {s.longest_game}"))
    return rows


def _rhythm(r: ReportData) -> RenderableType | None:
    if r.grid is not None and r.activity and r.activity.observed >= 6 * 3600:
        hourly = r.grid.hourly("online")
        if any(v is not None for v in hourly):
            parts: list[RenderableType] = [
                Text("Share of time online, by hour", style="muted"),
                hour_chart(hourly),
                Text(""),
                Text("Online by weekday and hour", style="muted"),
                heatmap(r.grid.matrix("online"), WEEKDAYS),
            ]
            return Group(*parts)
    if r.point_hours and sum(r.point_hours) >= 10:
        total = int(sum(r.point_hours))
        return Group(
            Text(f"When activity was recorded, by hour ({total:,} timestamps from achievements / last played)", style="muted"),
            hour_chart(r.point_hours),
        )
    return None


def _timezone(tz: TimezoneEstimate, r: ReportData) -> RenderableType:
    grid = PlainTable.grid(padding=(0, 2))
    grid.add_column(style="label", no_wrap=True, min_width=14)
    grid.add_column()
    if tz.offset is None:
        grid.add_row("Estimate", Text("Not enough data yet", style="muted"))
        for note in tz.notes[:3]:
            grid.add_row("", Text(note, style="muted"))
        return grid

    head = Text()
    head.append(tz.label, style="title")
    head.append("    confidence ", style="muted")
    head.append(tz.confidence.capitalize(), style=CONFIDENCE_STYLE.get(tz.confidence, ""))
    grid.add_row("Estimate", head)
    grid.add_row("Basis", tz.basis)
    grid.add_row("Likely range", tz.range_label)
    shift = tz.local_offset or 0.0
    if tz.quiet:
        start, length = tz.quiet
        grid.add_row("Quiet hours", _window_text(start, length, shift))
    if tz.peak:
        start, length = tz.peak
        grid.add_row("Busiest hours", _window_text(start, length, shift))
    if tz.regions:
        grid.add_row("Same clock as", ", ".join(tz.regions))
    if tz.country:
        name = geo.country_name(tz.country) or tz.country
        if tz.region:
            name = f"{geo.region_name(tz.country, tz.region) or tz.region}, {name}"
        offsets = ", ".join(geo.format_offset(o) for o in tz.country_offsets) or "?"
        grid.add_row("Profile location", Text.assemble(f"{name} ({offsets}) · ", _verdict(tz.country_match)))
    if tz.friends_country:
        share = f"{(tz.friends_share or 0):.0%} of {tz.friends_total} friends with a country"
        line = Text(f"{geo.country_name(tz.friends_country) or tz.friends_country} ({share})")
        if tz.friends_match is not None:
            line.append(" · ")
            line.append_text(_verdict(tz.friends_match))
        grid.add_row("Most friends in", line)

    evidence = PlainTable.grid(padding=(0, 1), collapse_padding=False)
    evidence.add_column(no_wrap=True, min_width=12)
    evidence.add_column(justify="right", no_wrap=True, style="muted", min_width=10)
    evidence.add_column(no_wrap=True, min_width=7)
    evidence.add_column(overflow="fold")
    for s in tz.sources:
        if s.best is None and not s.samples:
            continue
        best = Text(geo.format_offset(s.best) if s.best is not None else DASH)
        if not s.usable:
            best.stylize("muted")
        stability = Text()
        if s.usable:
            stability.append_text(hbar(s.agreement, 1.0, width=8))
            stability.append(f" {s.agreement:.0%} stable", style="muted")
        elif s.reason:
            stability.append(f"not used · {s.reason}", style="muted")
        evidence.add_row(s.label, f"{s.samples:,} {s.unit}", best, stability)
    grid.add_row("Evidence", evidence)
    notes = [n for n in tz.notes if " not used: " not in n]
    notes.append(
        "Timing-based: very late sleepers look 1–3 h further west, very early sleepers further east."
    )
    for i, note in enumerate(notes[:4]):
        grid.add_row("Notes" if i == 0 else "", Text(note, style="muted"))
    return grid


def _verdict(match: bool | None) -> Text:
    if match is True:
        return Text("consistent", style="ok")
    if match is False:
        return Text("does not match", style="warn")
    return Text("unknown zone", style="muted")


REASONS = {
    "stopped": "tracker not running",
    "paused": "tracker paused (computer asleep?)",
    "unreachable": "Steam unreachable",
    "unknown": "no data",
}


def _coverage(r: ReportData) -> RenderableType | None:
    """Play while appearing offline (counted as active) and time the tracker did not watch
    (unknown, never counted as offline)."""
    if not r.hidden and not r.gaps:
        return None
    grid = PlainTable.grid(padding=(0, 2))
    grid.add_column(style="label", no_wrap=True, min_width=14)
    grid.add_column()
    if r.hidden:
        total = sum(h.seconds for h in r.hidden)
        head = Text(f"{fmt.duration(total)} in {len(r.hidden)} stretch{'es' if len(r.hidden) != 1 else ''}")
        head.append("  · estimated from library playtime and achievement times; counted as active", style="muted")
        grid.add_row("While offline", head)
        for h in sorted(r.hidden, key=lambda x: x.end, reverse=True)[:6]:
            line = Text(f"{fmt.stamp(h.start, r.now)} → {fmt.clock(h.end, seconds=False)}  ")
            line.append(f"{h.game or 'unknown game'}", style="")
            line.append(f"  ~{fmt.duration(h.seconds)}", style="muted")
            evidence = ", ".join(sorted(h.evidence))
            line.append(f"  ({evidence})", style="muted")
            grid.add_row("", line)
    if r.gaps:
        total = sum(g.seconds for g in r.gaps)
        head = Text(f"{fmt.duration(total)} in {len(r.gaps)} gap{'s' if len(r.gaps) != 1 else ''}")
        head.append("  · unknown, never counted as offline", style="muted")
        grid.add_row("Not tracked", head)
        for g in sorted(r.gaps, key=lambda x: x.end, reverse=True)[:6]:
            line = Text(f"{fmt.stamp(g.start, r.now)} → {fmt.stamp(g.end, r.now)}  ")
            line.append(fmt.duration(g.seconds))
            line.append(f"  {REASONS.get(g.reason, g.reason)}", style="muted")
            grid.add_row("", line)
    return grid


def _partners(r: ReportData) -> RenderableType:
    grid = PlainTable.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, min_width=14)
    grid.add_column(justify="right", no_wrap=True)
    grid.add_column()
    for partner in r.partners[:6]:
        sure = "same lobby/server" if partner.basis == "confirmed" else "friends, same game at the same time"
        detail = Text(f"{partner.sessions} session{'s' if partner.sessions != 1 else ''}", style="muted")
        if partner.games:
            detail.append(f" · mostly {partner.games[0][0]}", style="muted")
        detail.append(f" · {sure}", style="ok" if partner.basis == "confirmed" else "muted")
        grid.add_row(partner.name, fmt.duration(partner.seconds), detail)
    return grid


def _hhmm(hour: float) -> str:
    minutes = int(round((hour % 24) * 60)) % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _window_text(start_utc: int, length: int, shift: float) -> Text:
    def span(offset: float) -> str:
        return f"{_hhmm(start_utc + offset)}–{_hhmm(start_utc + length + offset)}"

    text = Text(span(shift))
    text.append(" local", style="muted")
    text.append(f"  ·  {span(0)} UTC", style="muted")
    return text


def _games(r: ReportData, width: int) -> RenderableType | None:
    blocks: list[tuple[str, list[tuple[str, float, str]]]] = []
    if r.activity and r.activity.games:
        rows = [(name, secs, fmt.hours(secs)) for name, secs in r.activity.games[:6]]
        blocks.append(("Tracked play time", rows))
    lib = r.library_summary
    if lib and lib.recent:
        rows = [(g.name, g.minutes_2weeks * 60, fmt.minutes_as_hours(g.minutes_2weeks)) for g in lib.recent[:6]]
        blocks.append(("Last 2 weeks (Steam)", rows))
    if lib and lib.top:
        rows = [(g.name, g.minutes * 60, fmt.minutes_as_hours(g.minutes)) for g in lib.top[:6] if g.minutes]
        if rows:
            blocks.append(("All time (Steam)", rows))
    if not blocks:
        return None

    per_row = 3 if width >= 108 else 2 if width >= 76 else 1
    name_width = 18 if per_row == 3 else 22

    def block(title: str, rows: list[tuple[str, float, str]]) -> Group:
        table = PlainTable.grid(padding=(0, 1), collapse_padding=False)
        table.add_column(no_wrap=True, overflow="ellipsis", max_width=name_width)
        table.add_column(justify="right", no_wrap=True)
        table.add_column(no_wrap=True)
        top = max(v for _, v, _ in rows) or 1
        for name, value, label in rows:
            table.add_row(name, label, hbar(value, top, width=6))
        return Group(Text(title, style="muted"), table)

    outer = PlainTable.grid(padding=(0, 2))
    for _ in range(per_row):
        outer.add_column(vertical="top")
    rendered = [block(t, rows) for t, rows in blocks]
    for i in range(0, len(rendered), per_row):
        chunk = rendered[i : i + per_row]
        chunk += [""] * (per_row - len(chunk))
        outer.add_row(*chunk)
    return outer


def _timeline(items: list[TimelineItem], now: float) -> Table:
    grid = PlainTable.grid(padding=(0, 2))
    grid.add_column(style="muted", no_wrap=True)
    grid.add_column(no_wrap=True)
    grid.add_column(overflow="fold")
    for item in items:
        grid.add_row(
            fmt.stamp(item.at, now),
            Text(tag_text(item.kind), style=tag_style(item.kind)),
            Text(item.text, style="muted" if item.kind == "playtime" else ""),
        )
    return grid


__all__ = ["render_report", "dash"]

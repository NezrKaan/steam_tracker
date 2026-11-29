"""Formatting helpers shared by the engine, CLI and UI (no rich dependency)."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, tzinfo

_display_tz: tzinfo | None = None  # None -> system local time (DST aware)


def parse_timezone(name: str | None) -> tuple[tzinfo | None, str]:
    """Validate a display timezone name without applying it: (tzinfo or None for local, label)."""
    if not name or name.lower() == "local":
        return None, "local time"
    if name.upper() == "UTC":
        from datetime import timezone

        return timezone.utc, "UTC"
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name), name
    except Exception as exc:  # noqa: BLE001 - zoneinfo raises several error types
        raise ValueError(f"Unknown timezone {name!r} (use 'local', 'UTC' or an IANA name)") from exc


def set_display_timezone(name: str | None) -> str:
    """Configure the timezone used for all displayed times. Returns a label."""
    global _display_tz
    _display_tz, label = parse_timezone(name)
    return label


def to_display(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, _display_tz) if _display_tz else datetime.fromtimestamp(ts)


def display_offset_hours(ts: float | None = None) -> float:
    ts = time.time() if ts is None else ts
    dt = datetime.fromtimestamp(ts, _display_tz) if _display_tz else datetime.fromtimestamp(ts).astimezone()
    offset = dt.utcoffset() or timedelta(0)
    return offset.total_seconds() / 3600


def day_start(ts: float) -> float:
    """Timestamp of local (display tz) midnight for the day containing ts."""
    dt = to_display(ts).replace(hour=0, minute=0, second=0, microsecond=0)
    return dt.timestamp()


def duration(seconds: float | None, *, short: bool = False) -> str:
    if seconds is None:
        return "-"
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h" if not short else f"{days}d"
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m"
    return f"{secs}s"


def hours(seconds: float | None, decimals: int = 1) -> str:
    if seconds is None:
        return "-"
    value = seconds / 3600
    if value >= 100:
        return f"{value:,.0f} h"
    return f"{value:,.{decimals}f} h"


def minutes_as_hours(minutes: int | None) -> str:
    if not minutes:
        return "0 h"
    value = minutes / 60
    return f"{value:,.0f} h" if value >= 10 else f"{value:,.1f} h"


def ago(ts: float | None, now: float | None = None) -> str:
    if ts is None:
        return "never"
    now = time.time() if now is None else now
    delta = now - ts
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{int(delta // 60)}m ago"
    if delta < 86400:
        return f"{int(delta // 3600)}h ago"
    if delta < 86400 * 60:
        return f"{int(delta // 86400)}d ago"
    return to_display(ts).strftime("%Y-%m-%d")


def clock(ts: float, seconds: bool = True) -> str:
    return to_display(ts).strftime("%H:%M:%S" if seconds else "%H:%M")


def stamp(ts: float, now: float | None = None) -> str:
    """Compact timestamp: time only for today, date + time otherwise."""
    now = time.time() if now is None else now
    dt = to_display(ts)
    if dt.date() == to_display(now).date():
        return dt.strftime("%H:%M:%S")
    if dt.year == to_display(now).year:
        return dt.strftime("%b %d %H:%M")
    return dt.strftime("%Y-%m-%d %H:%M")


def date(ts: float | None) -> str:
    return to_display(ts).strftime("%Y-%m-%d") if ts else "-"


def account_age(created: int | None, now: float | None = None) -> str:
    if not created:
        return "-"
    now = time.time() if now is None else now
    days = int((now - created) // 86400)
    years, rem = divmod(days, 365)
    months = rem // 30
    if years:
        return f"{years}y {months}m"
    if months:
        return f"{months}m"
    return f"{days}d"


def percent(part: float, whole: float) -> str:
    return f"{(part / whole * 100):.0f}%" if whole else "-"

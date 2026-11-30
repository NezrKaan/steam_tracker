"""Plain-language conclusions drawn from a profile's data (English and Turkish).

Every insight is only produced when there is enough data behind it, and wording
stays factual ("consistent with", "likely") where the data supports a guess
rather than a fact.
"""
from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass
from typing import Any

from .analysis import geo
from .analysis.activity import ACTIVE_DAY, DAY, HOUR, TRACKED_DAY, daily_series, daily_windows, typical_day
from .collectors import bans_clean
from .report import ReportData

LANGS = ("en", "tr")


@dataclass
class Insight:
    id: str
    category: str  # data | timezone | schedule | activity | games | profile
    tone: str  # neutral | notable | warning
    text: str
    chart: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# Localised formatting
# --------------------------------------------------------------------------- #
T: dict[str, dict[str, str]] = {
    "en": {
        "clock_their": "their time",
        "clock_your": "your time",
        "data_thin": "Only {days} of tracking so far. Patterns become reliable after about a week of continuous tracking.",
        "tz_match": "Likely timezone {label} ({conf} confidence): activity timing agrees with the location on the profile ({country}).",
        "tz_near": "Likely timezone {label} ({conf} confidence): activity timing ({activity}) is consistent with the location on the profile ({country}).",
        "tz_mismatch": "Activity timing points to {label} ({conf} confidence), but the location on the profile, {country}, uses {country_zones}. The location may be outdated, or they keep unusual hours.",
        "tz_only": "Activity timing suggests {label} ({conf} confidence), likely range {range}. This assumes a typical sleep schedule.",
        "tz_friends": "Likely timezone {label} ({conf} confidence): activity timing is consistent with where most friends are ({country}, {share} of friends with a public country).",
        "tz_friends_profile": " The location on the profile ({profile}) does not match.",
        "hidden": "Played about {total} while appearing offline{games}. Found by comparing library playtime and achievement unlocks with the times the profile showed as offline; this time is counted as active everywhere.",
        "hidden_games": " (mostly {game})",
        "untracked": "The tracker was not watching for {total} in this period ({count}, longest {longest}). That time is shown as unknown and is never counted as offline.",
        "gaps_one": "1 gap",
        "gaps_many": "{n} gaps",
        "together_confirmed": "Plays together with {name} most: {total} in {sessions} (seen in the same lobby or server).",
        "together_likely": "Probably plays together with {name}: friends playing the same game at the same time for {total} in {sessions}.",
        "sessions_one": "1 session",
        "sessions_many": "{n} sessions",
        "friends_country": "{pct} of friends with a public country are in {country} ({n} of {total}).",
        "friends_spread": "Friends are spread across countries; the most common is {country} ({pct}).",
        "conf_high": "high",
        "conf_medium": "medium",
        "conf_low": "low",
        "peak_quiet": "Most active {peak} and usually offline {quiet} ({clock}).",
        "typical_day": "Usually comes online around {first} and logs off around {last} ({clock}).",
        "typical_regular": "Logoff time is very regular (most days within ±{spread}).",
        "typical_irregular": "Logoff times vary a lot from day to day.",
        "night_owl": "Night owl: {pct} of online time falls between 00:00 and 05:00 ({clock}).",
        "weekend_more": "Online more at weekends: {ratio}× the weekday average ({we} per weekend day vs {wd} per weekday).",
        "weekday_more": "More active on weekdays than at weekends ({wd} per weekday vs {we} per weekend day).",
        "weekend_same": "Similar amount of activity on weekdays and weekends (~{wd} online per day).",
        "work_hours": "Rarely online on weekday daytimes (09:00–17:00) but active at those hours at weekends, consistent with work or school hours.",
        "daily_avg": "Online {online} per day on average, {pct} of it in game.",
        "trend_up": "Online more lately: online time is up {pct} compared with the previous week.",
        "trend_down": "Online less lately: online time is down {pct} compared with the previous week.",
        "trend_flat": "Activity is steady week over week.",
        "every_day": "Online almost every day ({active} of {days} fully tracked days).",
        "occasional": "Online only occasionally ({active} of {days} fully tracked days).",
        "focus": "Mostly plays {game}: {pct} of tracked game time.",
        "variety": "Plays a mix of games; most time in {games}.",
        "sessions_long": "Long gaming sessions: median {median}, longest {longest} ({game}).",
        "sessions_short": "Short gaming sessions: median {median}, longest {longest} ({game}).",
        "sessions_typical": "Typical gaming session lasts {median}; the longest was {longest} ({game}).",
        "mobile": "Uses the Steam mobile app for {pct} of online time.",
        "idle": "Often idle: Steam shows Away/Snooze for {pct} of online time (client left running).",
        "library": "{count} games in the library, {unplayed} never played. Most played: {game} ({hours}).",
        "deck": "Plays on Steam Deck: {pct} of total playtime.",
        "bans": "Ban record: {bans}.",
        "bans_last": "last ban {days} days ago",
        "names": "Changed name {count} in the last 30 days (latest: {old} → {new}).",
        "times_one": "once",
        "times_many": "{n} times",
        "friends": "Friend list changes recently: +{added} / −{removed}.",
        "points": "Achievement unlocks and last-played times cluster around {peak} and almost never happen during {quiet} ({clock}).",
        "vac": "{n} VAC",
        "game_ban": "{n} game ban",
        "community": "community ban",
        "trade": "trade: {status}",
        "trade_probation": "probation",
        "trade_banned": "banned",
        "and": " and ",
    },
    "tr": {
        "clock_their": "onun saatiyle",
        "clock_your": "sizin saatinizle",
        "data_thin": "Şimdiye kadar sadece {days} takip verisi var. Kalıplar yaklaşık bir haftalık kesintisiz takipten sonra güvenilir hale gelir.",
        "tz_match": "Muhtemel saat dilimi {label} ({conf} güven): aktivite saatleri profildeki konumla ({country}) uyumlu.",
        "tz_near": "Muhtemel saat dilimi {label} ({conf} güven): aktivite saatleri ({activity}) profildeki konumla ({country}) tutarlı.",
        "tz_mismatch": "Aktivite saatleri {label} gösteriyor ({conf} güven), ama profildeki konum {country} ({country_zones}). Konum bilgisi eski olabilir ya da alışılmadık saatlerde aktif.",
        "tz_only": "Aktivite saatlerine göre {label} ({conf} güven), olası aralık {range}. Bu tahmin olağan bir uyku düzeni varsayar.",
        "tz_friends": "Muhtemel saat dilimi {label} ({conf} güven): aktivite saatleri arkadaşlarının çoğunun bulunduğu yerle tutarlı ({country}, ülkesi görünen arkadaşların {share} kadarı).",
        "tz_friends_profile": " Profildeki konum ({profile}) uyuşmuyor.",
        "hidden": "Çevrimdışı görünürken yaklaşık {total} oynadı{games}. Kütüphanedeki oynama süresi ve başarım saatleri, profilin çevrimdışı göründüğü saatlerle karşılaştırılarak bulundu; bu süre her yerde aktif zamana sayılıyor.",
        "hidden_games": " (çoğunlukla {game})",
        "untracked": "Bu dönemde takip toplam {total} yapılamadı ({count}, en uzunu {longest}). Bu süre bilinmiyor olarak gösteriliyor ve asla çevrimdışı sayılmıyor.",
        "gaps_one": "1 boşluk",
        "gaps_many": "{n} boşluk",
        "together_confirmed": "En çok {name} ile birlikte oynuyor: {sessions} içinde toplam {total} (aynı lobide veya sunucuda görüldüler).",
        "together_likely": "Muhtemelen {name} ile birlikte oynuyor: arkadaşlar, {sessions} içinde toplam {total} aynı anda aynı oyunu oynadı.",
        "sessions_one": "1 oturum",
        "sessions_many": "{n} oturum",
        "friends_country": "Ülkesi görünen arkadaşlarının {pct} kadarı {country} ülkesinde ({total} kişiden {n}).",
        "friends_spread": "Arkadaşları farklı ülkelere dağılmış; en yaygın ülke {country} ({pct}).",
        "conf_high": "yüksek",
        "conf_medium": "orta",
        "conf_low": "düşük",
        "peak_quiet": "En aktif olduğu saatler {peak}; genelde {quiet} arası çevrimdışı ({clock}).",
        "typical_day": "Genelde {first} civarı çevrimiçi oluyor, {last} civarı çıkıyor ({clock}).",
        "typical_regular": "Çıkış saati çok düzenli (çoğu gün ±{spread} içinde).",
        "typical_irregular": "Çıkış saatleri günden güne çok değişiyor.",
        "night_owl": "Gece kuşu: çevrimiçi süresinin {pct} kadarı 00:00–05:00 arasında ({clock}).",
        "weekend_more": "Hafta sonu daha çok çevrimiçi: hafta içi ortalamasının {ratio} katı (hafta sonu günde {we}, hafta içi {wd}).",
        "weekday_more": "Hafta içi daha aktif (hafta içi günde {wd}, hafta sonu {we}).",
        "weekend_same": "Hafta içi ve hafta sonu benzer düzeyde aktif (günde ~{wd}).",
        "work_hours": "Hafta içi gündüz (09:00–17:00) nadiren çevrimiçi, ama hafta sonu bu saatlerde aktif; bu, iş ya da okul saatleriyle uyumlu.",
        "daily_avg": "Ortalama günde {online} çevrimiçi; bunun {pct} kadarı oyunda.",
        "trend_up": "Son günlerde daha çok çevrimiçi: çevrimiçi süre önceki haftaya göre {pct} arttı.",
        "trend_down": "Son günlerde daha az çevrimiçi: çevrimiçi süre önceki haftaya göre {pct} azaldı.",
        "trend_flat": "Aktivite haftadan haftaya istikrarlı.",
        "every_day": "Neredeyse her gün çevrimiçi (tam takip edilen {days} günün {active} günü).",
        "occasional": "Sadece ara sıra çevrimiçi (tam takip edilen {days} günün {active} günü).",
        "focus": "Çoğunlukla {game} oynuyor: takip edilen oyun süresinin {pct} kadarı.",
        "variety": "Farklı oyunlar oynuyor; en çok vakit geçirdiği oyunlar: {games}.",
        "sessions_long": "Uzun oyun oturumları: ortanca {median}, en uzunu {longest} ({game}).",
        "sessions_short": "Kısa oyun oturumları: ortanca {median}, en uzunu {longest} ({game}).",
        "sessions_typical": "Tipik oyun oturumu {median} sürüyor; en uzunu {longest} ({game}).",
        "mobile": "Çevrimiçi süresinin {pct} kadarında Steam mobil uygulamasını kullanıyor.",
        "idle": "Sık sık boşta: çevrimiçi süresinin {pct} kadarında Steam Uzakta/Uykuda gösteriyor (istemci açık bırakılmış).",
        "library": "Kütüphanede {count} oyun var, {unplayed} tanesi hiç oynanmamış. En çok oynanan: {game} ({hours}).",
        "deck": "Steam Deck'te oynuyor: toplam oyun süresinin {pct} kadarı.",
        "bans": "Yasak kaydı: {bans}.",
        "bans_last": "son yasak {days} gün önce",
        "names": "Son 30 günde {count} isim değiştirdi (son: {old} → {new}).",
        "times_one": "bir kez",
        "times_many": "{n} kez",
        "friends": "Arkadaş listesinde son değişiklikler: +{added} / −{removed}.",
        "points": "Başarım açma ve son oynama zamanları {peak} arasında yoğunlaşıyor; {quiet} arasında neredeyse hiç yok ({clock}).",
        "vac": "{n} VAC yasağı",
        "game_ban": "{n} oyun yasağı",
        "community": "topluluk yasağı",
        "trade": "takas: {status}",
        "trade_probation": "deneme süresinde",
        "trade_banned": "yasaklı",
        "and": " ve ",
    },
}


def _t(lang: str, key: str, **params: Any) -> str:
    table = T.get(lang, T["en"])
    return table.get(key, T["en"][key]).format(**params)


def number(value: float, lang: str, decimals: int = 1) -> str:
    text = f"{value:,.{decimals}f}"
    if lang == "tr":
        text = text.replace(",", "_").replace(".", ",").replace("_", ".")
    return text


def pct(value: float, lang: str) -> str:
    return f"%{value * 100:.0f}" if lang == "tr" else f"{value * 100:.0f}%"


def dur(seconds: float, lang: str) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    nb = "\u00a0"  # keep numbers and units on one line
    if lang == "tr":
        if days:
            return f"{days}{nb}gün {hours}{nb}sa"
        if hours:
            return f"{hours}{nb}sa {minutes:02d}{nb}dk"
        return f"{minutes}{nb}dk"
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def hours_text(seconds: float, lang: str) -> str:
    value = seconds / 3600
    unit = "\u00a0saat" if lang == "tr" else "\u00a0h"
    return number(value, lang, 1 if value < 100 else 0) + unit


def clock(hour: float) -> str:
    minutes = int(round((hour % 24) * 60)) % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def window_text(start: float, length: float) -> str:
    return f"{clock(start)}–{clock(start + length)}"


def days_text(days: float, lang: str) -> str:
    if days < 1:
        return dur(days * DAY, lang)
    value = number(days, lang, 1)
    return f"{value} gün" if lang == "tr" else f"{value} days"


# --------------------------------------------------------------------------- #
def _hour_window(values: list[float | None], quiet: bool) -> tuple[int, int] | None:
    from .analysis.timezone import _window

    return _window(values, quiet=quiet)


def hourly_windows(r: ReportData) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """(peak, quiet) hours of the "online by hour of day" chart, in that chart's clock.

    One source for both the schedule insight and the quiet band drawn on the chart, so the
    two always agree. None until there are 3+ days and 18+ observed hours of the day.
    """
    a = r.activity
    if r.grid is None or a is None or a.days < 3:
        return None
    hourly = r.grid.hourly("online")
    if sum(1 for v in hourly if v is not None) < 18 or max(v or 0 for v in hourly) <= 0:
        return None
    peak = _hour_window(hourly, quiet=False)
    quiet = _hour_window(hourly, quiet=True)
    return (peak, quiet) if peak and quiet else None


# Daily activity first; game details last (and only when asked for).
CATEGORY_ORDER = ("timezone", "schedule", "activity", "data", "profile", "games")


def build_insights(r: ReportData, lang: str = "en", games: bool = True) -> list[Insight]:
    out = _build_insights(r, lang)
    if not games:
        out = [i for i in out if i.category != "games"]
    rank = {c: n for n, c in enumerate(CATEGORY_ORDER)}
    return sorted(out, key=lambda i: rank.get(i.category, len(rank)))


def _build_insights(r: ReportData, lang: str = "en") -> list[Insight]:
    lang = lang if lang in LANGS else "en"
    out: list[Insight] = []
    tz = r.timezone
    their_clock = bool(tz and tz.usable)
    clock_label = _t(lang, "clock_their" if their_clock else "clock_your")
    a = r.activity

    # -- data quality ------------------------------------------------------
    if r.presence and a is not None and a.days < 3:
        out.append(Insight("data_thin", "data", "neutral", _t(lang, "data_thin", days=days_text(a.days, lang)), "daily"))

    # -- timezone ------------------------------------------------------------
    if tz is not None and tz.local_offset is not None:
        conf = _t(lang, f"conf_{tz.confidence}") if tz.confidence in ("high", "medium", "low") else tz.confidence
        country = geo.country_name(tz.country, lang) or ""
        place = country
        if tz.region:
            place = f"{geo.region_name(tz.country, tz.region) or tz.region}, {country}"
        if tz.country_match:
            key = "tz_match" if tz.offset is not None and abs(tz.local_offset - tz.offset) < 0.01 else "tz_near"
            text = _t(lang, key, label=tz.label, conf=conf, country=place, activity=tz.activity_label)
        elif tz.corroboration == "friends":
            text = _t(
                lang, "tz_friends", label=tz.label, conf=conf,
                country=geo.country_name(tz.friends_country, lang) or tz.friends_country, share=pct(tz.friends_share or 0, lang),
            )
            if tz.country_match is False:
                text += _t(lang, "tz_friends_profile", profile=place)
        elif tz.country_match is False:
            zones = ", ".join(geo.format_offset(o) for o in tz.country_offsets[:3])
            text = _t(lang, "tz_mismatch", label=tz.label, conf=conf, country=place, country_zones=zones)
        else:
            text = _t(lang, "tz_only", label=tz.label, conf=conf, range=tz.range_label)
        tone = "notable" if tz.confidence == "high" else "neutral"
        out.append(Insight("timezone", "timezone", tone, text, "timezone"))

    rows = r.presence
    enough = a is not None and a.days >= 3
    offset = r.grid_offset

    # -- schedule ------------------------------------------------------------
    windows = hourly_windows(r)
    if windows:
        peak, quiet = windows
        out.append(
            Insight(
                "peak_quiet",
                "schedule",
                "neutral",
                _t(lang, "peak_quiet", peak=window_text(*peak), quiet=window_text(*quiet), clock=clock_label),
                "hourly",
            )
        )

    if not any(i.id == "peak_quiet" for i in out) and r.point_hours and sum(r.point_hours) >= 20:
        top = max(r.point_hours)
        scaled: list[float | None] = [v / top for v in r.point_hours]
        peak = _hour_window(scaled, quiet=False)
        quiet = _hour_window(scaled, quiet=True)
        if peak and quiet:
            out.append(
                Insight(
                    "points",
                    "schedule",
                    "neutral",
                    _t(lang, "points", peak=window_text(*peak), quiet=window_text(*quiet), clock=clock_label),
                    "points",
                )
            )

    usual = typical_day(daily_windows(rows, offset)) if rows else None
    if usual is not None:
        text = _t(
            lang, "typical_day", first=clock(usual.first), last=clock(usual.last), clock=clock_label
        )
        if usual.spread is not None and usual.spread <= 0.75:
            text += " " + _t(lang, "typical_regular", spread=dur(max(usual.spread, 0.25) * HOUR, lang))
        elif usual.spread is not None and usual.spread >= 2.5:
            text += " " + _t(lang, "typical_irregular")
        out.append(Insight("typical_day", "schedule", "neutral", text, "rhythm"))

    if enough and their_clock and r.grid is not None:
        night = sum(sum(r.grid.online[d][h] for h in range(0, 5)) for d in range(7))
        total_online = sum(sum(r.grid.online[d]) for d in range(7))
        if total_online > 3 * HOUR and night / total_online >= 0.15:
            out.append(
                Insight("night_owl", "schedule", "notable", _t(lang, "night_owl", pct=pct(night / total_online, lang), clock=clock_label), "hourly")
            )

    days = daily_series(rows, offset) if rows else []
    observed_days = [d for d in days if d.observed >= TRACKED_DAY]

    # -- weekdays vs weekends ------------------------------------------------
    weekdays = [d for d in observed_days if d.weekday < 5]
    weekends = [d for d in observed_days if d.weekday >= 5]
    if len(weekdays) >= 3 and len(weekends) >= 2:
        wd = statistics.fmean(d.online / d.observed * DAY for d in weekdays)
        we = statistics.fmean(d.online / d.observed * DAY for d in weekends)
        if wd > 0 and we / wd >= 1.4:
            text = _t(lang, "weekend_more", ratio=number(we / wd, lang), we=dur(we, lang), wd=dur(wd, lang))
            out.append(Insight("weekend", "schedule", "neutral", text, "heatmap"))
        elif we > 0 and wd / max(we, 1) >= 1.4:
            out.append(Insight("weekend", "schedule", "neutral", _t(lang, "weekday_more", wd=dur(wd, lang), we=dur(we, lang)), "heatmap"))
        elif wd > 0:
            out.append(Insight("weekend", "schedule", "neutral", _t(lang, "weekend_same", wd=dur(wd, lang)), "heatmap"))

        if their_clock and r.grid is not None:
            def share(day_range: range) -> float:
                on = sum(r.grid.online[d][h] for d in day_range for h in range(9, 17))
                cov = sum(r.grid.covered[d][h] for d in day_range for h in range(9, 17))
                return on / cov if cov else 0.0

            wd_share, we_share = share(range(0, 5)), share(range(5, 7))
            if we_share >= 0.2 and wd_share <= 0.3 * we_share:
                out.append(Insight("work_hours", "schedule", "notable", _t(lang, "work_hours"), "heatmap"))

    # -- coverage: hidden play and tracker gaps ---------------------------------
    hidden_total = sum(h.seconds for h in r.hidden)
    if hidden_total >= 15 * 60:
        games: dict[str, float] = {}
        for h in r.hidden:
            if h.game:
                games[h.game] = games.get(h.game, 0.0) + h.seconds
        main_game = max(games.items(), key=lambda kv: kv[1]) if games else None
        extra = _t(lang, "hidden_games", game=main_game[0]) if main_game and main_game[1] / hidden_total >= 0.5 else ""
        out.append(Insight("hidden", "activity", "notable", _t(lang, "hidden", total=dur(hidden_total, lang), games=extra), "strips"))
    gap_total = sum(g.seconds for g in r.gaps)
    if gap_total >= 30 * 60 and r.gaps:
        n = len(r.gaps)
        count = _t(lang, "gaps_one") if n == 1 else _t(lang, "gaps_many", n=n)
        longest = max(g.seconds for g in r.gaps)
        out.append(
            Insight("untracked", "data", "neutral", _t(lang, "untracked", total=dur(gap_total, lang), count=count, longest=dur(longest, lang)), "strips")
        )

    # -- volume & trend --------------------------------------------------------
    if a is not None and a.observed >= 6 * HOUR and a.online > 0:
        out.append(
            Insight(
                "daily_avg",
                "activity",
                "neutral",
                _t(lang, "daily_avg", online=dur(a.per_day(a.online), lang), pct=pct(a.in_game / a.online, lang)),
                "daily",
            )
        )
    if len(observed_days) >= 10:
        recent = [d for d in observed_days if d.day > observed_days[-1].day - 7]
        before = [d for d in observed_days if observed_days[-1].day - 14 < d.day <= observed_days[-1].day - 7]
        if len(recent) >= 4 and len(before) >= 4:
            now_avg = statistics.fmean(d.online / d.observed for d in recent)
            prev_avg = statistics.fmean(d.online / d.observed for d in before)
            if prev_avg > 0:
                change = now_avg / prev_avg - 1
                if change >= 0.25:
                    out.append(Insight("trend", "activity", "notable", _t(lang, "trend_up", pct=pct(change, lang)), "daily"))
                elif change <= -0.25:
                    out.append(Insight("trend", "activity", "notable", _t(lang, "trend_down", pct=pct(-change, lang)), "daily"))
                else:
                    out.append(Insight("trend", "activity", "neutral", _t(lang, "trend_flat"), "daily"))
    if len(observed_days) >= 5:
        active = sum(1 for d in observed_days if d.online >= ACTIVE_DAY)
        ratio = active / len(observed_days)
        if ratio >= 0.85:
            out.append(Insight("consistency", "activity", "neutral", _t(lang, "every_day", active=active, days=len(observed_days)), "daily"))
        elif ratio <= 0.35:
            out.append(Insight("consistency", "activity", "neutral", _t(lang, "occasional", active=active, days=len(observed_days)), "daily"))

    # -- games & sessions ------------------------------------------------------
    if a is not None and a.in_game >= 3 * HOUR and a.games:
        top_name, top_secs = a.games[0]
        share = top_secs / a.in_game
        if share >= 0.6:
            out.append(Insight("focus", "games", "neutral", _t(lang, "focus", game=top_name, pct=pct(share, lang)), "games"))
        elif len([g for g in a.games if g[1] / a.in_game >= 0.1]) >= 3:
            names = [n for n, _ in a.games[:3]]
            joined = ", ".join(names[:-1]) + _t(lang, "and") + names[-1]
            out.append(Insight("variety", "games", "neutral", _t(lang, "variety", games=joined), "games"))
    s = r.sessions
    if s is not None and s.complete >= 5 and s.longest_game:
        key = "sessions_long" if s.median >= 2 * HOUR else "sessions_short" if s.median <= 30 * 60 else "sessions_typical"
        out.append(
            Insight(
                "sessions",
                "games",
                "neutral",
                _t(lang, key, median=dur(s.median, lang), longest=dur(s.longest, lang), game=s.longest_game),
                "sessions",
            )
        )
    if a is not None and a.online >= 3 * HOUR:
        mobile = a.clients.get("mobile", 0.0)
        if mobile / a.online >= 0.1:
            out.append(Insight("mobile", "activity", "neutral", _t(lang, "mobile", pct=pct(mobile / a.online, lang)), "clients"))
        idle = a.states.get(3, 0.0) + a.states.get(4, 0.0)
        if idle / a.online >= 0.5:
            out.append(Insight("idle", "activity", "neutral", _t(lang, "idle", pct=pct(idle / a.online, lang)), "clients"))

    lib = r.library_summary
    if lib and lib.count and lib.top:
        unplayed = lib.count - lib.played
        top = lib.top[0]
        out.append(
            Insight(
                "library",
                "games",
                "neutral",
                _t(
                    lang,
                    "library",
                    count=number(lib.count, lang, 0),
                    unplayed=number(unplayed, lang, 0),
                    game=top.name,
                    hours=hours_text(top.minutes * 60, lang),
                ),
                "library",
            )
        )
        total = sum(lib.platforms.values())
        deck = lib.platforms.get("Steam Deck", 0)
        if total and deck / total >= 0.1:
            out.append(Insight("deck", "games", "neutral", _t(lang, "deck", pct=pct(deck / total, lang)), "library"))

    # -- profile -------------------------------------------------------------
    if r.bans and not bans_clean(r.bans):
        b = r.bans
        parts = []
        if b["vac_count"]:
            parts.append(_t(lang, "vac", n=b["vac_count"]))
        if b["game_bans"]:
            parts.append(_t(lang, "game_ban", n=b["game_bans"]))
        if b["community"]:
            parts.append(_t(lang, "community"))
        if b["economy"] not in ("none", ""):
            status = _t(lang, f"trade_{b['economy']}") if f"trade_{b['economy']}" in T["en"] else b["economy"]
            parts.append(_t(lang, "trade", status=status))
        text = ", ".join(parts)
        if b.get("days_since_last") and (b["vac_count"] or b["game_bans"]):
            text += f" ({_t(lang, 'bans_last', days=b['days_since_last'])})"
        out.append(Insight("bans", "profile", "warning", _t(lang, "bans", bans=text), None))

    recent_names = [n for n in r.name_history if r.now - n[0] <= 30 * DAY]
    if recent_names:
        count = len(recent_names)
        times = _t(lang, "times_one") if count == 1 else _t(lang, "times_many", n=count)
        latest = recent_names[0]
        out.append(Insight("names", "profile", "notable", _t(lang, "names", count=times, old=latest[1], new=latest[2]), None))

    if r.partners:
        best = r.partners[0]
        if best.seconds >= 20 * 60 or best.confirmed_seconds > 0:
            sessions = _t(lang, "sessions_one") if best.sessions == 1 else _t(lang, "sessions_many", n=best.sessions)
            key = "together_confirmed" if best.basis == "confirmed" else "together_likely"
            out.append(
                Insight("together", "profile", "notable" if best.basis == "confirmed" else "neutral",
                        _t(lang, key, name=best.name, total=dur(best.seconds, lang), sessions=sessions), "together")
            )

    fc = r.friend_countries or {}
    countries = {str(k): int(v) for k, v in (fc.get("countries") or {}).items() if v}
    with_country = sum(countries.values())
    if with_country >= 5:
        top_code, top_n = max(countries.items(), key=lambda kv: kv[1])
        top_name = geo.country_name(top_code, lang) or top_code
        top_share = top_n / with_country
        if top_share >= 0.4:
            line = _t(lang, "friends_country", pct=pct(top_share, lang), country=top_name, n=top_n, total=with_country)
        else:
            line = _t(lang, "friends_spread", country=top_name, pct=pct(top_share, lang))
        out.append(Insight("friend_countries", "profile", "neutral", line, "friends"))

    added = sum(1 for e in r.friend_changes if e["data"].get("change") == "added")
    removed = sum(1 for e in r.friend_changes if e["data"].get("change") == "removed")
    if added or removed:
        out.append(Insight("friends", "profile", "neutral", _t(lang, "friends", added=added, removed=removed), None))
    return out

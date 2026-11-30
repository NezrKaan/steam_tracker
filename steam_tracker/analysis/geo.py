"""Country / time-zone reference data used to interpret timezone estimates.

Offsets are computed with `zoneinfo` (so daylight saving time is respected). If the
tz database is unavailable (e.g. Windows without the `tzdata` package) the static
standard offsets below are used instead.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import cache

try:  # pragma: no cover - import guard
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment,misc]

# (IANA zone, ISO country, label, standard UTC offset in hours, major region)
ZONES: tuple[tuple[str, str, str, float, bool], ...] = (
    ("Pacific/Honolulu", "US", "Hawaii", -10, False),
    ("America/Anchorage", "US", "Alaska", -9, False),
    ("America/Los_Angeles", "US", "US Pacific", -8, True),
    ("America/Vancouver", "CA", "Canada Pacific", -8, False),
    ("America/Tijuana", "MX", "Baja California", -8, False),
    ("America/Denver", "US", "US Mountain", -7, False),
    ("America/Phoenix", "US", "Arizona", -7, False),
    ("America/Edmonton", "CA", "Canada Mountain", -7, False),
    ("America/Hermosillo", "MX", "Sonora", -7, False),
    ("America/Chicago", "US", "US Central", -6, True),
    ("America/Mexico_City", "MX", "Mexico", -6, True),
    ("America/Winnipeg", "CA", "Canada Central", -6, False),
    ("America/Guatemala", "GT", "Guatemala", -6, False),
    ("America/El_Salvador", "SV", "El Salvador", -6, False),
    ("America/Tegucigalpa", "HN", "Honduras", -6, False),
    ("America/Managua", "NI", "Nicaragua", -6, False),
    ("America/Costa_Rica", "CR", "Costa Rica", -6, False),
    ("America/New_York", "US", "US Eastern", -5, True),
    ("America/Toronto", "CA", "Canada Eastern", -5, True),
    ("America/Bogota", "CO", "Colombia", -5, True),
    ("America/Lima", "PE", "Peru", -5, True),
    ("America/Guayaquil", "EC", "Ecuador", -5, False),
    ("America/Panama", "PA", "Panama", -5, False),
    ("America/Cancun", "MX", "Quintana Roo", -5, False),
    ("America/Havana", "CU", "Cuba", -5, False),
    ("America/Jamaica", "JM", "Jamaica", -5, False),
    ("America/Rio_Branco", "BR", "Brazil (Acre)", -5, False),
    ("America/Santiago", "CL", "Chile", -4, True),
    ("America/Caracas", "VE", "Venezuela", -4, False),
    ("America/La_Paz", "BO", "Bolivia", -4, False),
    ("America/Manaus", "BR", "Brazil (Amazonas)", -4, False),
    ("America/Halifax", "CA", "Canada Atlantic", -4, False),
    ("America/Santo_Domingo", "DO", "Dominican Republic", -4, False),
    ("America/Puerto_Rico", "PR", "Puerto Rico", -4, False),
    ("America/Port_of_Spain", "TT", "Trinidad and Tobago", -4, False),
    ("America/St_Johns", "CA", "Newfoundland", -3.5, False),
    ("America/Sao_Paulo", "BR", "Brazil", -3, True),
    ("America/Argentina/Buenos_Aires", "AR", "Argentina", -3, True),
    ("America/Montevideo", "UY", "Uruguay", -3, False),
    ("America/Asuncion", "PY", "Paraguay", -3, False),
    ("Atlantic/Azores", "PT", "Azores", -1, False),
    ("Europe/London", "GB", "United Kingdom", 0, True),
    ("Europe/Dublin", "IE", "Ireland", 0, False),
    ("Europe/Lisbon", "PT", "Portugal", 0, False),
    ("Atlantic/Reykjavik", "IS", "Iceland", 0, False),
    ("Atlantic/Canary", "ES", "Canary Islands", 0, False),
    ("Africa/Accra", "GH", "Ghana", 0, False),
    ("Africa/Abidjan", "CI", "Côte d'Ivoire", 0, False),
    ("Africa/Dakar", "SN", "Senegal", 0, False),
    ("Europe/Berlin", "DE", "Germany", 1, True),
    ("Europe/Paris", "FR", "France", 1, True),
    ("Europe/Madrid", "ES", "Spain", 1, True),
    ("Europe/Rome", "IT", "Italy", 1, True),
    ("Europe/Warsaw", "PL", "Poland", 1, True),
    ("Europe/Amsterdam", "NL", "Netherlands", 1, False),
    ("Europe/Brussels", "BE", "Belgium", 1, False),
    ("Europe/Zurich", "CH", "Switzerland", 1, False),
    ("Europe/Vienna", "AT", "Austria", 1, False),
    ("Europe/Stockholm", "SE", "Sweden", 1, False),
    ("Europe/Oslo", "NO", "Norway", 1, False),
    ("Europe/Copenhagen", "DK", "Denmark", 1, False),
    ("Europe/Prague", "CZ", "Czechia", 1, False),
    ("Europe/Bratislava", "SK", "Slovakia", 1, False),
    ("Europe/Budapest", "HU", "Hungary", 1, False),
    ("Europe/Ljubljana", "SI", "Slovenia", 1, False),
    ("Europe/Zagreb", "HR", "Croatia", 1, False),
    ("Europe/Belgrade", "RS", "Serbia", 1, False),
    ("Europe/Sarajevo", "BA", "Bosnia and Herzegovina", 1, False),
    ("Europe/Podgorica", "ME", "Montenegro", 1, False),
    ("Europe/Skopje", "MK", "North Macedonia", 1, False),
    ("Europe/Tirane", "AL", "Albania", 1, False),
    ("Europe/Luxembourg", "LU", "Luxembourg", 1, False),
    ("Europe/Malta", "MT", "Malta", 1, False),
    ("Europe/Andorra", "AD", "Andorra", 1, False),
    ("Africa/Casablanca", "MA", "Morocco", 1, False),
    ("Africa/Algiers", "DZ", "Algeria", 1, False),
    ("Africa/Tunis", "TN", "Tunisia", 1, False),
    ("Africa/Lagos", "NG", "Nigeria", 1, False),
    ("Africa/Douala", "CM", "Cameroon", 1, False),
    ("Africa/Luanda", "AO", "Angola", 1, False),
    ("Europe/Kiev", "UA", "Ukraine", 2, True),
    ("Europe/Athens", "GR", "Greece", 2, False),
    ("Europe/Bucharest", "RO", "Romania", 2, False),
    ("Europe/Sofia", "BG", "Bulgaria", 2, False),
    ("Europe/Helsinki", "FI", "Finland", 2, False),
    ("Europe/Tallinn", "EE", "Estonia", 2, False),
    ("Europe/Riga", "LV", "Latvia", 2, False),
    ("Europe/Vilnius", "LT", "Lithuania", 2, False),
    ("Europe/Chisinau", "MD", "Moldova", 2, False),
    ("Asia/Nicosia", "CY", "Cyprus", 2, False),
    ("Europe/Kaliningrad", "RU", "Kaliningrad", 2, False),
    ("Asia/Jerusalem", "IL", "Israel", 2, False),
    ("Asia/Gaza", "PS", "Palestine", 2, False),
    ("Asia/Beirut", "LB", "Lebanon", 2, False),
    ("Africa/Cairo", "EG", "Egypt", 2, True),
    ("Africa/Tripoli", "LY", "Libya", 2, False),
    ("Africa/Johannesburg", "ZA", "South Africa", 2, False),
    ("Africa/Harare", "ZW", "Zimbabwe", 2, False),
    ("Africa/Lusaka", "ZM", "Zambia", 2, False),
    ("Africa/Khartoum", "SD", "Sudan", 2, False),
    ("Europe/Istanbul", "TR", "Türkiye", 3, True),
    ("Europe/Moscow", "RU", "Russia (Moscow)", 3, True),
    ("Asia/Riyadh", "SA", "Saudi Arabia", 3, True),
    ("Europe/Minsk", "BY", "Belarus", 3, False),
    ("Asia/Baghdad", "IQ", "Iraq", 3, False),
    ("Asia/Amman", "JO", "Jordan", 3, False),
    ("Asia/Damascus", "SY", "Syria", 3, False),
    ("Asia/Kuwait", "KW", "Kuwait", 3, False),
    ("Asia/Qatar", "QA", "Qatar", 3, False),
    ("Asia/Bahrain", "BH", "Bahrain", 3, False),
    ("Asia/Aden", "YE", "Yemen", 3, False),
    ("Africa/Nairobi", "KE", "Kenya", 3, False),
    ("Africa/Addis_Ababa", "ET", "Ethiopia", 3, False),
    ("Africa/Dar_es_Salaam", "TZ", "Tanzania", 3, False),
    ("Africa/Kampala", "UG", "Uganda", 3, False),
    ("Asia/Tehran", "IR", "Iran", 3.5, False),
    ("Asia/Dubai", "AE", "United Arab Emirates", 4, True),
    ("Asia/Muscat", "OM", "Oman", 4, False),
    ("Europe/Samara", "RU", "Russia (Samara)", 4, False),
    ("Asia/Tbilisi", "GE", "Georgia", 4, False),
    ("Asia/Yerevan", "AM", "Armenia", 4, False),
    ("Asia/Baku", "AZ", "Azerbaijan", 4, False),
    ("Indian/Mauritius", "MU", "Mauritius", 4, False),
    ("Indian/Reunion", "RE", "Réunion", 4, False),
    ("Asia/Kabul", "AF", "Afghanistan", 4.5, False),
    ("Asia/Karachi", "PK", "Pakistan", 5, True),
    ("Asia/Tashkent", "UZ", "Uzbekistan", 5, False),
    ("Asia/Almaty", "KZ", "Kazakhstan", 5, False),
    ("Asia/Yekaterinburg", "RU", "Russia (Yekaterinburg)", 5, False),
    ("Asia/Dushanbe", "TJ", "Tajikistan", 5, False),
    ("Asia/Ashgabat", "TM", "Turkmenistan", 5, False),
    ("Asia/Kolkata", "IN", "India", 5.5, True),
    ("Asia/Colombo", "LK", "Sri Lanka", 5.5, False),
    ("Asia/Kathmandu", "NP", "Nepal", 5.75, False),
    ("Asia/Dhaka", "BD", "Bangladesh", 6, False),
    ("Asia/Bishkek", "KG", "Kyrgyzstan", 6, False),
    ("Asia/Omsk", "RU", "Russia (Omsk)", 6, False),
    ("Asia/Yangon", "MM", "Myanmar", 6.5, False),
    ("Asia/Bangkok", "TH", "Thailand", 7, True),
    ("Asia/Ho_Chi_Minh", "VN", "Vietnam", 7, True),
    ("Asia/Jakarta", "ID", "Indonesia (West)", 7, True),
    ("Asia/Phnom_Penh", "KH", "Cambodia", 7, False),
    ("Asia/Vientiane", "LA", "Laos", 7, False),
    ("Asia/Novosibirsk", "RU", "Russia (Novosibirsk)", 7, False),
    ("Asia/Krasnoyarsk", "RU", "Russia (Krasnoyarsk)", 7, False),
    ("Asia/Shanghai", "CN", "China", 8, True),
    ("Asia/Singapore", "SG", "Singapore", 8, True),
    ("Asia/Manila", "PH", "Philippines", 8, True),
    ("Asia/Hong_Kong", "HK", "Hong Kong", 8, False),
    ("Asia/Taipei", "TW", "Taiwan", 8, False),
    ("Asia/Kuala_Lumpur", "MY", "Malaysia", 8, False),
    ("Australia/Perth", "AU", "Western Australia", 8, False),
    ("Asia/Makassar", "ID", "Indonesia (Central)", 8, False),
    ("Asia/Macau", "MO", "Macau", 8, False),
    ("Asia/Brunei", "BN", "Brunei", 8, False),
    ("Asia/Irkutsk", "RU", "Russia (Irkutsk)", 8, False),
    ("Asia/Ulaanbaatar", "MN", "Mongolia", 8, False),
    ("Asia/Tokyo", "JP", "Japan", 9, True),
    ("Asia/Seoul", "KR", "South Korea", 9, True),
    ("Asia/Pyongyang", "KP", "North Korea", 9, False),
    ("Asia/Jayapura", "ID", "Indonesia (East)", 9, False),
    ("Asia/Yakutsk", "RU", "Russia (Yakutsk)", 9, False),
    ("Australia/Darwin", "AU", "Northern Territory", 9.5, False),
    ("Australia/Adelaide", "AU", "South Australia", 9.5, False),
    ("Australia/Sydney", "AU", "Australia East", 10, True),
    ("Australia/Brisbane", "AU", "Queensland", 10, False),
    ("Asia/Vladivostok", "RU", "Russia (Vladivostok)", 10, False),
    ("Pacific/Port_Moresby", "PG", "Papua New Guinea", 10, False),
    ("Asia/Magadan", "RU", "Russia (Magadan)", 11, False),
    ("Pacific/Auckland", "NZ", "New Zealand", 12, True),
    ("Pacific/Fiji", "FJ", "Fiji", 12, False),
    ("Asia/Kamchatka", "RU", "Russia (Kamchatka)", 12, False),
)

COUNTRY_NAMES: dict[str, str] = {
    "AD": "Andorra", "AE": "United Arab Emirates", "AF": "Afghanistan", "AL": "Albania",
    "AM": "Armenia", "AO": "Angola", "AR": "Argentina", "AT": "Austria", "AU": "Australia",
    "AZ": "Azerbaijan", "BA": "Bosnia and Herzegovina", "BD": "Bangladesh", "BE": "Belgium",
    "BG": "Bulgaria", "BH": "Bahrain", "BN": "Brunei", "BO": "Bolivia", "BR": "Brazil",
    "BY": "Belarus", "CA": "Canada", "CH": "Switzerland", "CI": "Côte d'Ivoire", "CL": "Chile",
    "CM": "Cameroon", "CN": "China", "CO": "Colombia", "CR": "Costa Rica", "CU": "Cuba",
    "CY": "Cyprus", "CZ": "Czechia", "DE": "Germany", "DK": "Denmark", "DO": "Dominican Republic",
    "DZ": "Algeria", "EC": "Ecuador", "EE": "Estonia", "EG": "Egypt", "ES": "Spain",
    "ET": "Ethiopia", "FI": "Finland", "FJ": "Fiji", "FR": "France", "GB": "United Kingdom",
    "GE": "Georgia", "GH": "Ghana", "GR": "Greece", "GT": "Guatemala", "HK": "Hong Kong",
    "HN": "Honduras", "HR": "Croatia", "HU": "Hungary", "ID": "Indonesia", "IE": "Ireland",
    "IL": "Israel", "IN": "India", "IQ": "Iraq", "IR": "Iran", "IS": "Iceland", "IT": "Italy",
    "JM": "Jamaica", "JO": "Jordan", "JP": "Japan", "KE": "Kenya", "KG": "Kyrgyzstan",
    "KH": "Cambodia", "KP": "North Korea", "KR": "South Korea", "KW": "Kuwait", "KZ": "Kazakhstan",
    "LA": "Laos", "LB": "Lebanon", "LK": "Sri Lanka", "LT": "Lithuania", "LU": "Luxembourg",
    "LV": "Latvia", "LY": "Libya", "MA": "Morocco", "MD": "Moldova", "ME": "Montenegro",
    "MK": "North Macedonia", "MM": "Myanmar", "MN": "Mongolia", "MO": "Macau", "MT": "Malta",
    "MU": "Mauritius", "MX": "Mexico", "MY": "Malaysia", "NG": "Nigeria", "NI": "Nicaragua",
    "NL": "Netherlands", "NO": "Norway", "NP": "Nepal", "NZ": "New Zealand", "OM": "Oman",
    "PA": "Panama", "PE": "Peru", "PG": "Papua New Guinea", "PH": "Philippines", "PK": "Pakistan",
    "PL": "Poland", "PR": "Puerto Rico", "PS": "Palestine", "PT": "Portugal", "PY": "Paraguay",
    "QA": "Qatar", "RE": "Réunion", "RO": "Romania", "RS": "Serbia", "RU": "Russia",
    "SA": "Saudi Arabia", "SD": "Sudan", "SE": "Sweden", "SG": "Singapore", "SI": "Slovenia",
    "SK": "Slovakia", "SN": "Senegal", "SV": "El Salvador", "SY": "Syria", "TH": "Thailand",
    "TJ": "Tajikistan", "TM": "Turkmenistan", "TN": "Tunisia", "TR": "Türkiye",
    "TT": "Trinidad and Tobago", "TW": "Taiwan", "TZ": "Tanzania", "UA": "Ukraine", "UG": "Uganda",
    "US": "United States", "UY": "Uruguay", "UZ": "Uzbekistan", "VE": "Venezuela", "VN": "Vietnam",
    "XK": "Kosovo", "YE": "Yemen", "ZA": "South Africa", "ZM": "Zambia", "ZW": "Zimbabwe",
}

COUNTRY_NAMES_TR: dict[str, str] = {
    "AD": "Andorra", "AE": "Birleşik Arap Emirlikleri", "AF": "Afganistan", "AL": "Arnavutluk",
    "AM": "Ermenistan", "AO": "Angola", "AR": "Arjantin", "AT": "Avusturya", "AU": "Avustralya",
    "AZ": "Azerbaycan", "BA": "Bosna-Hersek", "BD": "Bangladeş", "BE": "Belçika", "BG": "Bulgaristan",
    "BH": "Bahreyn", "BN": "Brunei", "BO": "Bolivya", "BR": "Brezilya", "BY": "Belarus", "CA": "Kanada",
    "CH": "İsviçre", "CI": "Fildişi Sahili", "CL": "Şili", "CM": "Kamerun", "CN": "Çin", "CO": "Kolombiya",
    "CR": "Kosta Rika", "CU": "Küba", "CY": "Kıbrıs", "CZ": "Çekya", "DE": "Almanya", "DK": "Danimarka",
    "DO": "Dominik Cumhuriyeti", "DZ": "Cezayir", "EC": "Ekvador", "EE": "Estonya", "EG": "Mısır",
    "ES": "İspanya", "ET": "Etiyopya", "FI": "Finlandiya", "FJ": "Fiji", "FR": "Fransa",
    "GB": "Birleşik Krallık", "GE": "Gürcistan", "GH": "Gana", "GR": "Yunanistan", "GT": "Guatemala",
    "HK": "Hong Kong", "HN": "Honduras", "HR": "Hırvatistan", "HU": "Macaristan", "ID": "Endonezya",
    "IE": "İrlanda", "IL": "İsrail", "IN": "Hindistan", "IQ": "Irak", "IR": "İran", "IS": "İzlanda",
    "IT": "İtalya", "JM": "Jamaika", "JO": "Ürdün", "JP": "Japonya", "KE": "Kenya", "KG": "Kırgızistan",
    "KH": "Kamboçya", "KP": "Kuzey Kore", "KR": "Güney Kore", "KW": "Kuveyt", "KZ": "Kazakistan",
    "LA": "Laos", "LB": "Lübnan", "LK": "Sri Lanka", "LT": "Litvanya", "LU": "Lüksemburg", "LV": "Letonya",
    "LY": "Libya", "MA": "Fas", "MD": "Moldova", "ME": "Karadağ", "MK": "Kuzey Makedonya", "MM": "Myanmar",
    "MN": "Moğolistan", "MO": "Makao", "MT": "Malta", "MU": "Mauritius", "MX": "Meksika", "MY": "Malezya",
    "NG": "Nijerya", "NI": "Nikaragua", "NL": "Hollanda", "NO": "Norveç", "NP": "Nepal", "NZ": "Yeni Zelanda",
    "OM": "Umman", "PA": "Panama", "PE": "Peru", "PG": "Papua Yeni Gine", "PH": "Filipinler",
    "PK": "Pakistan", "PL": "Polonya", "PR": "Porto Riko", "PS": "Filistin", "PT": "Portekiz",
    "PY": "Paraguay", "QA": "Katar", "RE": "Réunion", "RO": "Romanya", "RS": "Sırbistan", "RU": "Rusya",
    "SA": "Suudi Arabistan", "SD": "Sudan", "SE": "İsveç", "SG": "Singapur", "SI": "Slovenya",
    "SK": "Slovakya", "SN": "Senegal", "SV": "El Salvador", "SY": "Suriye", "TH": "Tayland",
    "TJ": "Tacikistan", "TM": "Türkmenistan", "TN": "Tunus", "TR": "Türkiye", "TT": "Trinidad ve Tobago",
    "TW": "Tayvan", "TZ": "Tanzanya", "UA": "Ukrayna", "UG": "Uganda", "US": "ABD", "UY": "Uruguay",
    "UZ": "Özbekistan", "VE": "Venezuela", "VN": "Vietnam", "XK": "Kosova", "YE": "Yemen",
    "ZA": "Güney Afrika", "ZM": "Zambiya", "ZW": "Zimbabve",
}

# Zone labels that are not simply a country name.
ZONE_LABELS_TR: dict[str, str] = {
    "US Pacific": "ABD Pasifik", "Canada Pacific": "Kanada Pasifik", "Baja California": "Aşağı Kaliforniya",
    "US Mountain": "ABD Dağ saati", "Canada Mountain": "Kanada Dağ saati", "US Central": "ABD Merkez",
    "Canada Central": "Kanada Merkez", "US Eastern": "ABD Doğu", "Canada Eastern": "Kanada Doğu",
    "Brazil (Acre)": "Brezilya (Acre)", "Brazil (Amazonas)": "Brezilya (Amazonas)",
    "Canada Atlantic": "Kanada Atlantik", "Azores": "Azor Adaları", "Canary Islands": "Kanarya Adaları",
    "Russia (Moscow)": "Rusya (Moskova)", "Russia (Samara)": "Rusya (Samara)",
    "Russia (Yekaterinburg)": "Rusya (Yekaterinburg)", "Russia (Omsk)": "Rusya (Omsk)",
    "Indonesia (West)": "Endonezya (Batı)", "Russia (Novosibirsk)": "Rusya (Novosibirsk)",
    "Russia (Krasnoyarsk)": "Rusya (Krasnoyarsk)", "Western Australia": "Batı Avustralya",
    "Indonesia (Central)": "Endonezya (Orta)", "Russia (Irkutsk)": "Rusya (İrkutsk)",
    "Indonesia (East)": "Endonezya (Doğu)", "Russia (Yakutsk)": "Rusya (Yakutsk)",
    "Northern Territory": "Kuzey Bölgesi (Avustralya)", "South Australia": "Güney Avustralya",
    "Australia East": "Doğu Avustralya", "Russia (Vladivostok)": "Rusya (Vladivostok)",
    "Russia (Magadan)": "Rusya (Magadan)", "Russia (Kamchatka)": "Rusya (Kamçatka)",
}

_EXTRA_COUNTRY_ZONES = {"XK": ("Europe/Belgrade",)}


def country_name(code: str | None, lang: str = "en") -> str | None:
    if not code:
        return None
    code = code.upper()
    if lang == "tr" and code in COUNTRY_NAMES_TR:
        return COUNTRY_NAMES_TR[code]
    return COUNTRY_NAMES.get(code, code)


def zone_label(label: str, country: str, lang: str = "en") -> str:
    if lang != "tr":
        return label
    if label in ZONE_LABELS_TR:
        return ZONE_LABELS_TR[label]
    if label == COUNTRY_NAMES.get(country):
        return COUNTRY_NAMES_TR.get(country, label)
    return label


@cache
def _zone(name: str):
    if ZoneInfo is None:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def tz_database_available() -> bool:
    return _zone("Europe/Istanbul") is not None


def zone_offset_hours(zone: str, at_ts: float, fallback: float | None = None) -> float | None:
    tz = _zone(zone)
    if tz is None:
        return fallback
    offset = datetime.fromtimestamp(at_ts, timezone.utc).astimezone(tz).utcoffset()
    return offset.total_seconds() / 3600 if offset is not None else fallback


def country_offsets(code: str | None, at_ts: float) -> list[float]:
    """Distinct UTC offsets (hours) in use in a country at a moment in time."""
    if not code:
        return []
    code = code.upper()
    offsets: set[float] = set()
    for zone, cc, _label, std, _major in ZONES:
        if cc == code:
            value = zone_offset_hours(zone, at_ts, std)
            if value is not None:
                offsets.add(value)
    for zone in _EXTRA_COUNTRY_ZONES.get(code, ()):
        value = zone_offset_hours(zone, at_ts)
        if value is not None:
            offsets.add(value)
    return sorted(offsets)


# Steam's `locstatecode` for countries spanning several timezones. Only the United States and
# Canada are covered: Steam uses postal abbreviations there, which makes the mapping reliable.
# States split between zones list every zone they use.
_ET, _CT, _MT, _PT = "America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"
REGION_ZONES: dict[tuple[str, str], tuple[str, ...]] = {
    **{("US", code): (_ET,) for code in (
        "CT", "DE", "DC", "GA", "ME", "MD", "MA", "NH", "NJ", "NY", "NC", "OH", "PA", "RI", "SC", "VT", "VA", "WV",
    )},
    **{("US", code): (_ET, _CT) for code in ("FL", "IN", "KY", "MI", "TN")},
    **{("US", code): (_CT,) for code in ("AL", "AR", "IL", "IA", "LA", "MN", "MS", "MO", "OK", "WI")},
    **{("US", code): (_CT, _MT) for code in ("TX", "KS", "NE", "ND", "SD")},
    **{("US", code): (_MT,) for code in ("CO", "MT", "NM", "UT", "WY")},
    ("US", "ID"): (_MT, _PT),
    ("US", "OR"): (_PT, _MT),
    ("US", "AZ"): ("America/Phoenix",),
    **{("US", code): (_PT,) for code in ("CA", "NV", "WA")},
    ("US", "AK"): ("America/Anchorage",),
    ("US", "HI"): ("Pacific/Honolulu",),
    ("US", "PR"): ("America/Puerto_Rico",),
    ("US", "GU"): ("Pacific/Guam",),
    ("CA", "BC"): ("America/Vancouver",),
    ("CA", "AB"): ("America/Edmonton",),
    ("CA", "SK"): ("America/Regina",),
    ("CA", "MB"): ("America/Winnipeg",),
    ("CA", "ON"): ("America/Toronto", "America/Winnipeg"),
    ("CA", "QC"): ("America/Toronto",),
    ("CA", "NB"): ("America/Moncton",),
    ("CA", "NS"): ("America/Halifax",),
    ("CA", "PE"): ("America/Halifax",),
    ("CA", "NL"): ("America/St_Johns",),
    ("CA", "YT"): ("America/Whitehorse",),
    ("CA", "NT"): ("America/Yellowknife",),
    ("CA", "NU"): ("America/Iqaluit", "America/Winnipeg", "America/Edmonton"),
}

REGION_NAMES: dict[tuple[str, str], str] = {
    ("US", "AL"): "Alabama", ("US", "AK"): "Alaska", ("US", "AZ"): "Arizona", ("US", "AR"): "Arkansas",
    ("US", "CA"): "California", ("US", "CO"): "Colorado", ("US", "CT"): "Connecticut", ("US", "DE"): "Delaware",
    ("US", "DC"): "District of Columbia", ("US", "FL"): "Florida", ("US", "GA"): "Georgia", ("US", "HI"): "Hawaii",
    ("US", "ID"): "Idaho", ("US", "IL"): "Illinois", ("US", "IN"): "Indiana", ("US", "IA"): "Iowa",
    ("US", "KS"): "Kansas", ("US", "KY"): "Kentucky", ("US", "LA"): "Louisiana", ("US", "ME"): "Maine",
    ("US", "MD"): "Maryland", ("US", "MA"): "Massachusetts", ("US", "MI"): "Michigan", ("US", "MN"): "Minnesota",
    ("US", "MS"): "Mississippi", ("US", "MO"): "Missouri", ("US", "MT"): "Montana", ("US", "NE"): "Nebraska",
    ("US", "NV"): "Nevada", ("US", "NH"): "New Hampshire", ("US", "NJ"): "New Jersey", ("US", "NM"): "New Mexico",
    ("US", "NY"): "New York", ("US", "NC"): "North Carolina", ("US", "ND"): "North Dakota", ("US", "OH"): "Ohio",
    ("US", "OK"): "Oklahoma", ("US", "OR"): "Oregon", ("US", "PA"): "Pennsylvania", ("US", "RI"): "Rhode Island",
    ("US", "SC"): "South Carolina", ("US", "SD"): "South Dakota", ("US", "TN"): "Tennessee", ("US", "TX"): "Texas",
    ("US", "UT"): "Utah", ("US", "VT"): "Vermont", ("US", "VA"): "Virginia", ("US", "WA"): "Washington",
    ("US", "WV"): "West Virginia", ("US", "WI"): "Wisconsin", ("US", "WY"): "Wyoming", ("US", "PR"): "Puerto Rico",
    ("US", "GU"): "Guam",
    ("CA", "BC"): "British Columbia", ("CA", "AB"): "Alberta", ("CA", "SK"): "Saskatchewan", ("CA", "MB"): "Manitoba",
    ("CA", "ON"): "Ontario", ("CA", "QC"): "Quebec", ("CA", "NB"): "New Brunswick", ("CA", "NS"): "Nova Scotia",
    ("CA", "PE"): "Prince Edward Island", ("CA", "NL"): "Newfoundland and Labrador", ("CA", "YT"): "Yukon",
    ("CA", "NT"): "Northwest Territories", ("CA", "NU"): "Nunavut",
}


def region_offsets(country: str | None, region: str | None, at_ts: float) -> list[float]:
    """UTC offsets used in a state/province, or [] when it isn't mapped."""
    if not country or not region:
        return []
    zones = REGION_ZONES.get((country.upper(), str(region).upper()))
    if not zones:
        return []
    return sorted({v for z in zones if (v := zone_offset_hours(z, at_ts)) is not None})


def region_name(country: str | None, region: str | None) -> str | None:
    if not country or not region:
        return None
    return REGION_NAMES.get((country.upper(), str(region).upper()))


def regions_for_offset(offset: float, at_ts: float, limit: int = 6, lang: str = "en") -> list[str]:
    """Example places that use a given UTC offset at a moment in time (major first)."""
    exact: list[tuple[bool, str]] = []
    near: list[tuple[bool, str]] = []
    for zone, cc, label, std, major in ZONES:
        value = zone_offset_hours(zone, at_ts, std)
        if value is None:
            continue
        label = zone_label(label, cc, lang)
        if abs(value - offset) < 0.01:
            exact.append((major, label))
        elif abs(value - offset) <= 0.5:
            near.append((major, label))
    ordered = [lbl for major, lbl in exact if major] + [lbl for major, lbl in exact if not major]
    ordered += [lbl for major, lbl in near if major] + [lbl for major, lbl in near if not major]
    seen: list[str] = []
    for label in ordered:
        if label not in seen:
            seen.append(label)
    return seen[:limit]


def format_offset(offset: float | None) -> str:
    if offset is None:
        return "UTC?"
    sign = "+" if offset >= 0 else "-"
    total = round(abs(offset) * 60)
    hours, minutes = divmod(total, 60)
    return f"UTC{sign}{hours}" if minutes == 0 else f"UTC{sign}{hours}:{minutes:02d}"

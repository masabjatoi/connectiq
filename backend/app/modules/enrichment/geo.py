"""Countries and cities named in text: job titles and company names. Deterministic, no network.

Only clear mentions count. Names that are also first names, US states or parts of other names (Jordan, Georgia,
Chad, Mexico as in New Mexico, Austin, Milan) are left out, and so are cities that exist in two countries
(Hyderabad, Birmingham).
Two-letter codes are matched only in capitals (UK, UAE), never "us". A text naming two different countries says
nothing about where someone is, so it gives no answer.
"""

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from app.core import countries

# Canonical name -> other ways people write it (matched case-insensitively, as whole words).
COUNTRIES: dict[str, tuple[str, ...]] = {
    "Pakistan": ("pakistani",),
    "United Arab Emirates": ("united arab emirates", "emirates"),
    "Saudi Arabia": ("saudi arabia", "saudi", "ksa"),
    "Qatar": (),
    "Bahrain": (),
    "Kuwait": (),
    "Oman": (),
    "Egypt": (),
    "Turkey": ("türkiye", "turkiye"),
    "India": (),
    "Bangladesh": (),
    "Sri Lanka": (),
    "Nepal": (),
    "Afghanistan": (),
    "Iran": (),
    "Iraq": (),
    "Lebanon": (),
    "China": (),
    "Hong Kong": (),
    "Japan": (),
    "South Korea": ("korea",),
    "Singapore": (),
    "Malaysia": (),
    "Indonesia": (),
    "Philippines": (),
    "Thailand": (),
    "Vietnam": (),
    "Australia": (),
    "New Zealand": (),
    "United States": ("united states", "usa", "u.s.a"),
    "Canada": (),
    "Brazil": (),
    "Argentina": (),
    "United Kingdom": ("united kingdom", "uk", "england", "scotland", "britain", "great britain"),
    "Ireland": (),
    "Germany": ("deutschland",),
    "France": (),
    "Netherlands": ("the netherlands",),
    "Belgium": (),
    "Switzerland": (),
    "Austria": (),
    "Italy": (),
    "Spain": (),
    "Portugal": (),
    "Sweden": (),
    "Norway": (),
    "Denmark": (),
    "Finland": (),
    "Poland": (),
    "Estonia": (),
    "Czech Republic": ("czechia",),
    "Romania": (),
    "Hungary": (),
    "Greece": (),
    "Cyprus": (),
    "Malta": (),
    "Luxembourg": (),
    "Ukraine": (),
    "Russia": (),
    "Kazakhstan": (),
    "Uzbekistan": (),
    "Azerbaijan": (),
    "Nigeria": (),
    "Kenya": (),
    "South Africa": (),
    "Morocco": (),
    "Tunisia": (),
    "Ethiopia": (),
    "Ghana": (),
    "Rwanda": (),
}

# Short codes, matched only when written in capitals.
CODES: dict[str, str] = {
    "UAE": "United Arab Emirates",
    "KSA": "Saudi Arabia",
    "UK": "United Kingdom",
    "USA": "United States",
    "U.S.": "United States",
    "NZ": "New Zealand",
}

# City -> country. Cities that exist in more than one country are left out.
CITIES: dict[str, str] = {
    # Pakistan
    "Karachi": "Pakistan",
    "Lahore": "Pakistan",
    "Islamabad": "Pakistan",
    "Rawalpindi": "Pakistan",
    "Faisalabad": "Pakistan",
    "Peshawar": "Pakistan",
    "Multan": "Pakistan",
    "Quetta": "Pakistan",
    "Sialkot": "Pakistan",
    "Gujranwala": "Pakistan",
    "Abbottabad": "Pakistan",
    "Bahawalpur": "Pakistan",
    "Sargodha": "Pakistan",
    "Sukkur": "Pakistan",
    "Mardan": "Pakistan",
    "Gwadar": "Pakistan",
    # Gulf and Middle East
    "Dubai": "United Arab Emirates",
    "Abu Dhabi": "United Arab Emirates",
    "Sharjah": "United Arab Emirates",
    "Ajman": "United Arab Emirates",
    "Riyadh": "Saudi Arabia",
    "Jeddah": "Saudi Arabia",
    "Dammam": "Saudi Arabia",
    "Khobar": "Saudi Arabia",
    "NEOM": "Saudi Arabia",
    "Doha": "Qatar",
    "Manama": "Bahrain",
    "Muscat": "Oman",
    "Kuwait City": "Kuwait",
    "Cairo": "Egypt",
    "Istanbul": "Turkey",
    "Ankara": "Turkey",
    "Amman": "Jordan",
    "Beirut": "Lebanon",
    # South and East Asia
    "Bangalore": "India",
    "Bengaluru": "India",
    "Mumbai": "India",
    "New Delhi": "India",
    "Delhi": "India",
    "Pune": "India",
    "Chennai": "India",
    "Gurgaon": "India",
    "Gurugram": "India",
    "Noida": "India",
    "Dhaka": "Bangladesh",
    "Colombo": "Sri Lanka",
    "Kathmandu": "Nepal",
    "Kabul": "Afghanistan",
    "Kuala Lumpur": "Malaysia",
    "Jakarta": "Indonesia",
    "Manila": "Philippines",
    "Bangkok": "Thailand",
    "Ho Chi Minh City": "Vietnam",
    "Hanoi": "Vietnam",
    "Shanghai": "China",
    "Beijing": "China",
    "Shenzhen": "China",
    "Tokyo": "Japan",
    "Seoul": "South Korea",
    "Sydney": "Australia",
    "Melbourne": "Australia",
    "Brisbane": "Australia",
    "Auckland": "New Zealand",
    # North America
    "New York": "United States",
    "NYC": "United States",
    "San Francisco": "United States",
    "Silicon Valley": "United States",
    "Bay Area": "United States",
    "Seattle": "United States",
    "Boston": "United States",
    "Chicago": "United States",
    "Los Angeles": "United States",
    "San Diego": "United States",
    "San Jose": "United States",
    "Denver": "United States",
    "Atlanta": "United States",
    "Dallas": "United States",
    "Houston": "United States",
    "Miami": "United States",
    "Washington DC": "United States",
    "Toronto": "Canada",
    "Vancouver": "Canada",
    "Montreal": "Canada",
    "Calgary": "Canada",
    "Ottawa": "Canada",
    "Mississauga": "Canada",
    # Europe
    "London": "United Kingdom",
    "Manchester": "United Kingdom",
    "Edinburgh": "United Kingdom",
    "Glasgow": "United Kingdom",
    "Leeds": "United Kingdom",
    "Bristol": "United Kingdom",
    "Dublin": "Ireland",
    "Berlin": "Germany",
    "Munich": "Germany",
    "Hamburg": "Germany",
    "Frankfurt": "Germany",
    "Cologne": "Germany",
    "Stuttgart": "Germany",
    "Paris": "France",
    "Lyon": "France",
    "Amsterdam": "Netherlands",
    "Rotterdam": "Netherlands",
    "Eindhoven": "Netherlands",
    "Brussels": "Belgium",
    "Zurich": "Switzerland",
    "Geneva": "Switzerland",
    "Vienna": "Austria",
    "Rome": "Italy",
    "Madrid": "Spain",
    "Barcelona": "Spain",
    "Lisbon": "Portugal",
    "Stockholm": "Sweden",
    "Oslo": "Norway",
    "Copenhagen": "Denmark",
    "Helsinki": "Finland",
    "Warsaw": "Poland",
    "Krakow": "Poland",
    "Tallinn": "Estonia",
    "Prague": "Czech Republic",
    "Bucharest": "Romania",
    "Budapest": "Hungary",
    "Athens": "Greece",
    "Kyiv": "Ukraine",
    # Africa
    "Lagos": "Nigeria",
    "Nairobi": "Kenya",
    "Johannesburg": "South Africa",
    "Cape Town": "South Africa",
    "Casablanca": "Morocco",
    "Kigali": "Rwanda",
    "Accra": "Ghana",
}

# Countries accepted as an answer (from research or from you) but never matched in text: their names are also
# first names, US states, or parts of other names.
ANSWER_ONLY = (
    "Jordan",
    "Georgia",
    "Mexico",
    "Chad",
    "Niger",
    "Mali",
    "Armenia",
    "Belarus",
    "Serbia",
    "Croatia",
    "Slovakia",
    "Slovenia",
    "Bulgaria",
    "Lithuania",
    "Latvia",
    "Iceland",
    "Israel",
    "Palestine",
    "Syria",
    "Yemen",
    "Libya",
    "Algeria",
    "Sudan",
    "Tanzania",
    "Uganda",
    "Zambia",
    "Zimbabwe",
    "Senegal",
    "Cameroon",
    "Ivory Coast",
    "Colombia",
    "Chile",
    "Peru",
    "Venezuela",
    "Ecuador",
    "Uruguay",
    "Paraguay",
    "Bolivia",
    "Costa Rica",
    "Panama",
    "Guatemala",
    "Dominican Republic",
    "Puerto Rico",
    "Jamaica",
    "Taiwan",
    "Cambodia",
    "Myanmar",
    "Mongolia",
    "Maldives",
    "Bhutan",
    "Kyrgyzstan",
    "Tajikistan",
    "Turkmenistan",
    "Mauritius",
    "Brunei",
    "Macau",
    "Fiji",
)
KNOWN = sorted({*COUNTRIES, *CITIES.values(), *CODES.values(), *ANSWER_ONLY} | countries.NAMES)


@dataclass(frozen=True)
class Place:
    country: str
    city: str | None
    matched: str  # the words found in the text, for the evidence note


@lru_cache(maxsize=1)
def _patterns() -> tuple[re.Pattern[str], re.Pattern[str], dict[str, str], dict[str, str]]:
    words: dict[str, str] = {}
    for name, aliases in COUNTRIES.items():
        words[name.casefold()] = name
        for a in aliases:
            if a.upper() not in CODES:  # codes are matched in capitals only
                words[a.casefold()] = name
    cities = {c.casefold(): c for c in CITIES}
    alternatives = sorted({*words, *cities}, key=len, reverse=True)
    loose = re.compile(r"(?<![\w-])(" + "|".join(re.escape(a) for a in alternatives) + r")(?![\w-])", re.I)
    codes = re.compile(
        r"(?<![\w.])(" + "|".join(re.escape(c) for c in sorted(CODES, key=len, reverse=True)) + r")(?!\w)"
    )
    return loose, codes, words, cities


# ISO 3166-1 alpha-2 code for every country (all 249), as data providers report them ("PK", "AE").
ISO2: dict[str, str] = {c.code: c.name for c in countries.all_countries()}


def from_iso2(code: str | None) -> str | None:
    """The country for a two-letter code ("pk" or "PK"), or None for anything else. "UK" is accepted for GB."""
    c = (code or "").strip().upper()
    return ISO2.get("GB" if c == "UK" else c)


def canonical(value: str | None) -> str | None:
    """A country as ConnectIQ writes it ("UAE" -> "United Arab Emirates"), or the text itself when unknown."""
    if not value or not value.strip():
        return None
    text = " ".join(value.split())
    if text.upper() in CODES:
        return CODES[text.upper()]
    named = countries.normalize(
        text
    )  # any ISO name, alias or code: "PK", "PAK", "Islamic Republic of Pakistan"
    if named:
        return named
    _, _, words, cities = _patterns()
    key = text.casefold()
    if key in words:
        return words[key]
    if key in cities:
        return CITIES[cities[key]]
    return text


def is_country(value: str | None) -> bool:
    """True when the text names a country (or its code or alias), not a city or anything else."""
    if not value or not value.strip():
        return False
    text = " ".join(value.split())
    if text.upper() in CODES or countries.lookup(text):
        return True
    _, _, words, _ = _patterns()
    return text.casefold() in words or text.casefold() in {k.casefold() for k in KNOWN}


def find(text: str | None) -> Place | None:
    """The one country a text names, with the city when a city named it. None when there's none, or several."""
    if not text:
        return None
    loose, codes, words, cities = _patterns()
    found: dict[str, Place] = {}
    for m in loose.finditer(text):
        key = m.group(1).casefold()
        if key in cities:
            city = cities[key]
            country = CITIES[city]
            prev = found.get(country)
            if prev is None or prev.city is None:
                found[country] = Place(country, city, m.group(1))
        else:
            country = words[key]
            found.setdefault(country, Place(country, None, m.group(1)))
    for m in codes.finditer(text):
        country = CODES[m.group(1)]
        found.setdefault(country, Place(country, None, m.group(1)))
    if len(found) != 1:
        return None
    return next(iter(found.values()))


# Other names people and providers use for a city: the key is folded (lower case, no macrons).
CITY_ALIASES: dict[str, str] = {
    "lyallpur": "Faisalabad",
    "pindi": "Rawalpindi",
    "karachi city": "Karachi",
    "lahore city": "Lahore",
    "lahore cantt": "Lahore",
    "lahore cantonment": "Lahore",
    "islamabad capital territory": "Islamabad",
    "federal capital": "Islamabad",
    "karachi central": "Karachi",
    "karachi east": "Karachi",
    "karachi west": "Karachi",
    "karachi south": "Karachi",
    "korangi": "Karachi",
    "malir": "Karachi",
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
}
# Provinces and states a profile may give instead of a city: not a city, so no city is recorded.
REGIONS: frozenset[str] = frozenset(
    {
        "punjab",
        "sindh",
        "khyber pakhtunkhwa",
        "balochistan",
        "gilgit-baltistan",
        "azad kashmir",
        "azad jammu and kashmir",
        "federally administered tribal areas",
    }
)
# Administrative words around a city name ("Lahore District", "Greater London", "Dallas-Fort Worth Metroplex").
_CITY_AFFIXES = re.compile(
    r"^(greater)\s+|\s+(district|division|tehsil|capital territory|metropolitan area|metro area|metroplex|bay area|region|area)$",
    re.IGNORECASE,
)


def _fold(text: str) -> str:
    """Lower case without macrons and other accents, for comparing spellings: "Islāmābād" -> "islamabad"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


@lru_cache(maxsize=1)
def _city_keys() -> dict[str, str]:
    keys = {_fold(c): c for c in CITIES}
    keys.update({k: v for k, v in CITY_ALIASES.items()})
    return keys


def standard_city(value: str | None) -> str | None:
    """One spelling per city: "Lahore District" and "Lahore" -> "Lahore", "Islāmābād" -> "Islamabad".

    A city ConnectIQ knows gets its standard name; any other keeps its own words, with only administrative words
    ("District", "Division", "Greater") and macrons taken off. None when nothing is left, or it is a country.
    """
    if not value or not value.strip():
        return None
    text = " ".join(value.split(",")[0].split())
    while True:
        trimmed = _CITY_AFFIXES.sub("", text).strip()
        if trimmed == text:
            break
        text = trimmed
    if not text or is_country(text) or _fold(text) in REGIONS:
        return None
    known = _city_keys().get(_fold(text))
    if known:
        return known
    # Macrons (U+0304) are a transliteration habit, not part of how the name is written in English.
    return unicodedata.normalize(
        "NFC", "".join(ch for ch in unicodedata.normalize("NFD", text) if ch != "\u0304")
    )

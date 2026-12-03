"""Pure cleaning functions for one cell. No database, no I/O."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import quote, unquote, urlsplit

MAX_TEXT = 500
_SPACES = re.compile(r"\s+")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SLUG = re.compile(r"^[^/\s?#]{2,200}$")


def clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = unicodedata.normalize("NFC", value)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    text = _SPACES.sub(" ", text).strip()
    return text[:MAX_TEXT] or None


@dataclass(frozen=True)
class ProfileUrl:
    url: str  # https://www.linkedin.com/in/<slug>
    key: str  # in/<slug>, lower-case, decoded: the identity used for duplicate detection


def normalize_profile_url(value: str | None) -> ProfileUrl | None:
    """A LinkedIn member profile URL, or None if the value isn't one."""
    raw = clean_text(value)
    if not raw:
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() not in ("http", "https") or not (
        host == "linkedin.com" or host.endswith(".linkedin.com")
    ):
        return None
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) < 2 or segments[0].lower() != "in":
        return None
    slug = unicodedata.normalize("NFC", unquote(segments[1])).strip().lower()
    if not _SLUG.match(slug):
        return None
    return ProfileUrl(url=f"https://www.linkedin.com/in/{quote(slug, safe='-_.~')}", key=f"in/{slug}")


_TEXT_FORMATS = ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y")
_SLASH = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def slash_order(values: list[str]) -> str:
    """For numeric a/b/yyyy dates in one file: 'dmy' if any first part is over 12, else 'mdy' (LinkedIn's US default)."""
    for v in values:
        m = _SLASH.match(v.strip())
        if m and int(m.group(1)) > 12:
            return "dmy"
    return "mdy"


def parse_date(value: str | None, order: str = "mdy") -> date | None:
    text = clean_text(value)
    if not text:
        return None
    for fmt in _TEXT_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    m = _SLASH.match(text)
    if m:
        a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        day, month = (a, b) if order == "dmy" else (b, a)
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return None


def normalize_email(value: str | None) -> str | None:
    text = clean_text(value)
    if not text:
        return None
    text = text.lower()
    return text if _EMAIL.match(text) and len(text) <= 254 else None


# Legal-form words dropped from the end of a company name, so "Acme", "Acme Inc." and "ACME (Pvt) Ltd" match.
COMPANY_SUFFIXES = frozenset(
    {
        "inc", "incorporated", "llc", "ltd", "limited", "pvt", "private", "corp", "corporation", "co",
        "gmbh", "plc", "llp", "lp", "pte", "pty", "smc", "bv", "nv", "ag", "sa", "srl", "sarl", "spa",
        "kk", "sdn", "bhd", "oy", "ab", "as",
    }
)  # fmt: skip


def company_key(value: str | None) -> str | None:
    """A company name in a form for grouping: lower case, no accents or punctuation, no legal suffix."""
    if not value:
        return None
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower().replace("&", " and ")
    words: list[str] = []
    previous_was_letter = False
    for word in re.sub(r"[^a-z0-9]+", " ", text).split():
        is_letter = len(word) == 1 and word.isalpha()
        if is_letter and previous_was_letter:
            words[-1] += word  # "S.A." / "L.L.C." arrive as single letters: one word ("sa", "llc")
        else:
            words.append(word)
        previous_was_letter = is_letter
    while len(words) > 1 and words[-1] in COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words) or None

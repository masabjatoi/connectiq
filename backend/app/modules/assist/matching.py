"""Deciding whether a web result is about a contact, before any of it reaches the model.

Web search engines treat quotes as a hint, so a search for "Ali Khan" "Acme" also returns other Ali Khans and pages
about Acme that never mention him. The model was asked to notice that and still mixed people up, so the decision is
made here, in plain code that can be tested: a result is about the contact only if it names them AND their company
(or is their own profile page). Same-name results without the company are kept apart, never summarized.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from app.modules.connections.normalize import company_key

# Words in a name that don't identify anyone.
NAME_NOISE = frozenset(
    {"mr", "mrs", "ms", "miss", "dr", "prof", "engr", "eng", "sir", "jr", "sr", "ii", "iii", "iv", "phd", "mba",
     "md", "cpa", "pmp", "cfa", "acca", "ca", "pe", "msc", "bsc", "ma", "ba"}
)  # fmt: skip

# Company names that say nothing about where someone works: searching for them finds unrelated pages.
GENERIC_COMPANIES = frozenset(
    {"confidential", "self employed", "selfemployed", "self", "freelance", "freelancer", "freelancing",
     "independent", "independent consultant", "stealth", "stealth mode", "stealth startup", "stealth mode startup",
     "none", "na", "n a", "not applicable", "unemployed", "retired", "student", "home", "private", "various",
     "multiple", "upwork", "fiverr"}
)  # fmt: skip

Match = Literal["person", "name_only"]


def fold(text: str | None) -> str:
    """Lower case, no accents, every run of non-letters and non-digits turned into one space."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def name_tokens(full_name: str | None) -> list[str]:
    """The words that identify a person: "Dr. Sara  Ahmed, PMP" gives ["sara", "ahmed"]."""
    if not full_name:
        return []
    main = full_name.split(",")[0]  # LinkedIn names often carry credentials after a comma
    return [w for w in fold(main).split() if len(w) > 1 and w not in NAME_NOISE]


def _has_words(folded: str, words: str) -> bool:
    return bool(words) and f" {words} " in f" {folded} "


def name_position(text: str, tokens: list[str]) -> int:
    """Where the text names this person, or -1. The first and last name must be together: "sara ahmed", "sara k
    ahmed" (up to two middle words) or "ahmed sara" (as in "Ahmed, Sara"). A one-word name needs 3 letters.
    Takes text already passed through `fold`."""
    if not tokens or (len(tokens) == 1 and len(tokens[0]) < 3):
        return -1
    first, last = re.escape(tokens[0]), re.escape(tokens[-1])
    if len(tokens) == 1:
        pattern = rf"(?:^| )({first})(?: |$)"
    else:
        pattern = rf"(?:^| )({first}(?: [a-z0-9]+){{0,2}} {last}|{last} {first})(?: |$)"
    found = re.search(pattern, text)
    return found.start(1) if found else -1


def mentions_person(text: str, tokens: list[str]) -> bool:
    return name_position(text, tokens) >= 0


@dataclass(frozen=True)
class Company:
    """How a company name may appear in a page: as words ("code ninety") or joined, as in a domain or a handle
    ("codeninety.com", "@codeninety")."""

    words: str
    joined: str


def company_terms(company: str | None) -> Company | None:
    """None when the company can't confirm anything: missing, generic ("Self-employed") or too short."""
    key = company_key(company)
    if not key or key in GENERIC_COMPANIES:
        return None
    words = fold(key)
    joined = words.replace(" ", "")
    if len(joined) < 3:
        return None
    return Company(words=words, joined=joined)


def mentions_company(text: str, company: Company) -> bool:
    """Whole words only, so "Meta" doesn't match "metadata". Takes text already passed through `fold`."""
    return _has_words(text, company.words) or _has_words(text, company.joined)


def _profile_key(url: str | None) -> str:
    if not url:
        return ""
    url = url.lower().split("?")[0].split("#")[0].rstrip("/")
    return re.sub(r"^https?://([a-z]{2,3}\.)?(www\.)?", "", url)


def classify(
    title: str,
    url: str,
    snippet: str,
    tokens: list[str],
    company: Company | None,
    profile_url: str | None = None,
) -> Match | None:
    """ "person": names the contact and their company, or is their own profile page.
    "name_only": names someone with the same name but not the company, so it may be someone else.
    None: doesn't name them."""
    if profile_url and _profile_key(url) == _profile_key(profile_url):
        return "person"
    text = fold(f"{title} {url} {snippet}")
    if not mentions_person(text, tokens):
        return None
    if company is not None and mentions_company(text, company):
        return "person"
    return "name_only"


def about_company(title: str, url: str, snippet: str, company: Company) -> bool:
    return mentions_company(fold(f"{title} {url} {snippet}"), company)


def site(url: str) -> str:
    """The host of a page without "www.", for telling whether two pages come from the same website."""
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host

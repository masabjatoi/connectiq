"""Who is a founder, judged only by the title they gave themselves. Pure and deterministic: no model, no network.

Claimed: their own title says founder or co-founder. Potential: it says they run or own a business, which is not the
same thing. Everyone else is not listed. A title never confirms anyone: that takes a public source, or you.
"""

import re
from dataclasses import dataclass

# Words that contain "founder", "owner" or "CEO" but describe someone else's job.
_NOT_ABOUT_THEM = re.compile(
    r"founder'?s'?\s+office|founders?\s+associate|founding\s+(?!partner)\w+"
    r"|\b(?:assistant|secretary|advisor|adviser|aide|chief\s+of\s+staff|reporting)\b[^|,;]*?\bto\b[^|,;]*?\b(?:ceo|founder|chief executive|md)\b"
    r"|\b(?:ea|pa)\s+to\b[^|,;]*"
    r"|\b(?:deputy|vice|assistant|associate)\s+(?:ceo|chief executive|managing director)\b"
    r"|\b(?:product|process(?:ing)?|solutions?|service|data|platform|systems?|application|risk|control|project|"
    r"program(?:me)?|content|asset|budget|domain|value stream)\s+owner\b",
    re.I,
)
_FOUNDER = re.compile(r"\b(co[\s-]*)?founder\b", re.I)
_PAST = re.compile(r"\b(?:ex|former|formerly|past|previous(?:ly)?)\b[\s-]*(?:co[\s-]*)?founder\b", re.I)
_TECHNICAL = re.compile(r"\b(cto|chief technology|technical|engineer|architect|developer)\b", re.I)
_POTENTIAL: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\bfounding\s+partner\b", re.I), "founder", "founding partner"),
    (re.compile(r"\bentrepreneur\b(?!\s+in\s+residence)", re.I), "entrepreneur", "entrepreneur"),
    (re.compile(r"\b(?:owner|proprietor)\b", re.I), "owner", "owner"),
    (re.compile(r"\bceo\b|\bchief executive\b", re.I), "chief_executive", "chief executive"),
    (re.compile(r"\bmanaging director\b", re.I), "managing_director", "managing director"),
)


@dataclass(frozen=True)
class Verdict:
    status: str  # claimed | potential
    role: str
    reason: str


def from_title(title: str | None) -> Verdict | None:
    """The verdict for one job title, or None when it doesn't suggest a founder."""
    if not title or not title.strip():
        return None
    rest = _NOT_ABOUT_THEM.sub(" ", title)
    if _PAST.search(rest):
        without = _PAST.sub(" ", rest)
        if not _FOUNDER.search(without):
            return Verdict("potential", "founder", "Their title says they founded a company before.")
        rest = without
    m = _FOUNDER.search(rest)
    if m:
        role = "co_founder" if m.group(1) else "technical_founder" if _TECHNICAL.search(rest) else "founder"
        return Verdict("claimed", role, "Only their own LinkedIn title says so.")
    for pattern, role, words in _POTENTIAL:
        if pattern.search(rest):
            return Verdict(
                "potential", role, f"Their title says {words}, which doesn't prove they founded the company."
            )
    return None


def avoided(companies: list[str], *texts: str | None) -> str | None:
    """The company on your list that one of these texts names, if any (whole words, any case)."""
    for company in companies:
        words = [re.escape(w) for w in re.findall(r"\w+", company)]
        if not words:
            continue
        pattern = re.compile(r"(?<!\w)" + r"[\W_]*".join(words) + r"(?!\w)", re.I)
        if any(t and pattern.search(t) for t in texts):
            return company
    return None

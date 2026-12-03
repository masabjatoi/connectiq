"""Deterministic classification of a position (job title) into categories. Pure functions, no LLM.

A contact can be in several categories ("CTO" is C-level and Technology). Matching is on whole words of a
normalized title. Change RULES_VERSION whenever a rule changes; each job records the version it used.
"""

import re
import unicodedata
from dataclasses import dataclass

RULES_VERSION = "2026-12-03.2"


@dataclass(frozen=True)
class Category:
    key: str
    label: str


CATEGORIES: tuple[Category, ...] = (
    Category("founder", "Founder"),
    Category("c_level", "C-level & Board"),
    Category("hr_recruitment", "HR & Recruitment"),
    Category("technology", "Technology & Engineering"),
    Category("sales_bd", "Sales & Business Development"),
    Category("marketing", "Marketing"),
    Category("finance", "Finance"),
    Category("operations", "Operations"),
    Category("product_design", "Product & Design"),
    Category("consulting", "Consulting"),
    Category("education_research", "Education & Research"),
    Category("student", "Student / Early career"),
    Category("other", "Other"),
    Category("unknown", "Unknown (no position)"),
)
CATEGORY_KEYS = tuple(c.key for c in CATEGORIES)
CATEGORY_LABELS = {c.key: c.label for c in CATEGORIES}

# Phrases are matched as whole words against the normalized title (see `normalize_title`).
RULES: dict[str, tuple[str, ...]] = {
    "founder": (
        "founder",
        "co founder",
        "cofounder",
        "founding partner",
        "business owner",
        "co owner",
        "proprietor",
    ),
    "c_level": (
        "ceo",
        "cto",
        "cfo",
        "coo",
        "cmo",
        "cio",
        "ciso",
        "cpo",
        "cro",
        "chro",
        "cdo",
        "cso",
        "cco",
        "chief",
        "managing director",
        "president",
        "chairman",
        "chairwoman",
        "chairperson",
    ),
    "hr_recruitment": (
        "hr",
        "human resources",
        "human resource",
        "recruiter",
        "recruiting",
        "recruitment",
        "talent",
        "talent acquisition",
        "people operations",
        "people and culture",
        "people culture",
        "people partner",
        "head of people",
        "hrbp",
        "sourcer",
        "headhunter",
        "staffing",
        "payroll",
    ),
    "technology": (
        "engineer",
        "engineering",
        "developer",
        "software",
        "programmer",
        "devops",
        "sre",
        "full stack",
        "fullstack",
        "frontend",
        "front end",
        "backend",
        "back end",
        "data scientist",
        "data science",
        "data engineer",
        "data analyst",
        "machine learning",
        "ml",
        "ai",
        "artificial intelligence",
        "llm",
        "nlp",
        "computer vision",
        "deep learning",
        "mlops",
        "cloud",
        "architect",
        "qa",
        "sqa",
        "tester",
        "test automation",
        "cyber",
        "cybersecurity",
        "security analyst",
        "information technology",
        "it manager",
        "it support",
        "it specialist",
        "it officer",
        "it executive",
        "it director",
        "head of it",
        "it consultant",
        "it administrator",
        "technical",
        "tech lead",
        "android",
        "ios",
        "flutter",
        "react",
        "python",
        "java",
        "mern",
        "database",
        "dba",
        "system administrator",
        "sysadmin",
        "blockchain",
        "cto",
        "business intelligence",
        "bi",
        "analytics engineer",
    ),
    "sales_bd": (
        "sales",
        "business development",
        "bd",
        "bdr",
        "sdr",
        "account executive",
        "account manager",
        "partnerships",
        "presales",
        "pre sales",
        "key account",
        "inside sales",
        "revenue",
        "client acquisition",
        "lead generation",
    ),
    "marketing": (
        "marketing",
        "marketer",
        "seo",
        "content",
        "brand",
        "branding",
        "growth",
        "social media",
        "digital marketing",
        "copywriter",
        "communications",
        "public relations",
        "pr",
        "community manager",
        "cmo",
        "performance marketing",
        "campaign",
    ),
    "finance": (
        "finance",
        "financial",
        "accountant",
        "accounting",
        "accounts payable",
        "accounts receivable",
        "audit",
        "auditor",
        "controller",
        "treasury",
        "tax",
        "investment",
        "investor",
        "banking",
        "banker",
        "cfo",
        "actuary",
        "bookkeeper",
        "credit",
        "fp a",
        "chartered accountant",
        "acca",
    ),
    "operations": (
        "operations",
        "ops",
        "supply chain",
        "logistics",
        "procurement",
        "project manager",
        "program manager",
        "programme manager",
        "project coordinator",
        "office manager",
        "administrator",
        "admin",
        "coo",
        "executive assistant",
        "virtual assistant",
        "customer success",
        "customer support",
        "customer service",
        "chief of staff",
    ),
    "product_design": (
        "product manager",
        "product owner",
        "product lead",
        "head of product",
        "product designer",
        "ux",
        "ui",
        "designer",
        "design",
        "graphic",
        "creative director",
        "cpo",
    ),
    "consulting": ("consultant", "consulting", "advisor", "adviser", "advisory", "freelancer", "freelance"),
    "education_research": (
        "teacher",
        "lecturer",
        "professor",
        "researcher",
        "research",
        "phd",
        "instructor",
        "tutor",
        "teaching assistant",
        "trainer",
        "faculty",
        "postdoc",
        "academic",
    ),
    "student": (
        "student",
        "intern",
        "internship",
        "trainee",
        "fresh graduate",
        "graduate trainee",
        "aspiring",
        "undergraduate",
        "fresher",
        "apprentice",
    ),
}

# Phrases that count only at the start of a role: "Owner & CEO" is a founder, "Process Owner" is not.
LEADING: dict[str, tuple[str, ...]] = {"founder": ("owner",)}

# Phrases that look like a rule but mean something else; removed before matching.
EXCLUSIONS: dict[str, tuple[str, ...]] = {
    # "Account Executive" is a sales job; "Executive Assistant" an operations job: neither is C-level.
    "c_level": (
        "account executive",
        "executive assistant",
        "chief of staff",
        "assistant to the ceo",
        "assistant to ceo",
        "office of the ceo",
        "vice president",
    ),
    "founder": (
        "product owner",
        "process owner",
        "business owner relations",
        "founders office",
        "founder s office",
        "assistant to the founder",
    ),
    # "Head of People Analytics" stays HR; "Talent" alone in a creative title is rare enough to accept.
    "technology": ("it recruiter", "technical recruiter", "tech recruiter", "it sales"),
}

ABBREVIATIONS = {
    "sr": "senior",
    "jr": "junior",
    "mgr": "manager",
    "dir": "director",
    "vp": "vice president",
    "svp": "senior vice president",
    "evp": "executive vice president",
    "asst": "assistant",
    "ta": "talent acquisition",
    "biz": "business",
    "dev": "developer",
    "eng": "engineer",
}

_IGNORED_SEGMENT = re.compile(r"^(ex|former|formerly|previously|prev)\b")
_SPLIT = re.compile(r"\s*(?:\||·|•|,|;|/|\s-\s|\s–\s|\s—\s)\s*")
# "Engineer at Acme" / "Founder @ Acme": what follows is a company name, never classified.
_COMPANY_TAIL = re.compile(r"(?:\s+at\s+|\s*@\s*).*$")


def _ascii_lower(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower()


def normalize_title(value: str) -> str:
    text = re.sub(r"[^a-z0-9&+]+", " ", _ascii_lower(value).replace("&", " and "))
    words = [ABBREVIATIONS.get(w, w) for w in text.split()]
    return " " + " ".join(words) + " "


def segments(position: str) -> list[str]:
    """Split a headline into roles and drop past ones ("ex-Google", "former CTO")."""
    parts = [_COMPANY_TAIL.sub("", p).strip() for p in _SPLIT.split(_ascii_lower(position))]
    kept = [p for p in parts if p and not _IGNORED_SEGMENT.match(p.lstrip("-").strip())]
    return [normalize_title(p) for p in kept]


def _contains(text: str, phrase: str) -> bool:
    return f" {phrase} " in text


@dataclass(frozen=True)
class Classification:
    categories: tuple[str, ...]
    matched: dict[str, str]  # category -> the phrase that matched (for explanation)


def classify(position: str | None) -> Classification:
    if not position or not position.strip():
        return Classification(("unknown",), {})
    found: dict[str, str] = {}
    for text in segments(position):
        for category, phrases in RULES.items():
            if category in found:
                continue
            masked = text
            for excluded in sorted(EXCLUSIONS.get(category, ()), key=len, reverse=True):
                masked = masked.replace(f" {excluded} ", " ")
            for phrase in phrases:
                if _contains(masked, phrase):
                    found[category] = phrase
                    break
            else:
                for phrase in LEADING.get(category, ()):
                    if masked.startswith(f" {phrase} "):
                        found[category] = phrase
                        break
    if not found:
        return Classification(("other",), {})
    ordered = tuple(k for k in CATEGORY_KEYS if k in found)
    return Classification(ordered, found)

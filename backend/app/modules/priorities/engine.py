"""Deterministic, explainable scoring of one contact for one objective.

Pure functions: no database, no clock (today is passed in), no LLM. The same inputs always give the same result,
and `inputs_hash` changes only when something the score uses changes, so unchanged contacts aren't rescored.

A score ranks people for an objective. It is a prioritization, not a probability of a job, referral or reply.
Unknown information is never treated as a mismatch: it is listed as missing and lowers confidence instead.
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

from app.modules.enrichment import geo
from app.modules.priorities.objectives import DIMENSIONS

# 2: countries matched by canonical name ("UAE" = "United Arab Emirates")
# 3: someone who hasn't answered you is not suggested again
ENGINE_VERSION = 3

EXCLUDED_STATUSES = ("do_not_contact", "not_interested")
# Fit from the role itself (category and title words) counts up to this; preferences use the rest.
ROLE_CAP = 85
ROLE_EVIDENCE = ("category", "position")
_SURE = ("verified", "manually_verified")

# Company size bands (as stored on companies.size_band) that each company type matches.
COMPANY_TYPE_SIZES: dict[str, tuple[str, ...]] = {
    "startup": ("1-10", "2-10", "11-50"),
    "small_business": ("1-10", "2-10", "11-50", "51-200"),
    "mid_size": ("51-200", "201-500", "501-1000"),
    "enterprise": ("1001-5000", "5001-10000", "10001+", "1001+"),
}


@dataclass(frozen=True)
class Signals:
    """What is known about a contact, as the score uses it."""

    position: str | None = None
    company_name: str | None = None
    country: str | None = None
    email: str | None = None
    categories: tuple[str, ...] = ()
    seniority: str = "unknown"
    connected_on: date | None = None
    messages_sent: int = 0
    messages_received: int = 0
    last_message_at: datetime | None = None
    last_reply_at: datetime | None = None
    status: str | None = None
    company_industry: str | None = None
    company_hq_country: str | None = None
    company_size_band: str | None = None
    field_status: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Preferences:
    countries: tuple[str, ...] = ()
    industries: tuple[str, ...] = ()
    work_arrangement: str | None = None
    company_types: tuple[str, ...] = ()


@dataclass(frozen=True)
class Factor:
    dimension: str
    label: str
    points: int  # within its dimension, 0-100 scale; negative lowers it
    evidence: str  # the field the factor comes from


@dataclass(frozen=True)
class Result:
    score: int
    dimensions: dict[str, int]
    positives: list[Factor]
    negatives: list[Factor]
    missing: list[str]
    confidence: str
    recommended_action: str
    inputs_hash: str

    def factors_json(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "positives": [asdict(f) for f in self.positives],
            "negatives": [asdict(f) for f in self.negatives],
        }


def _norm(value: str | None) -> str:
    return (value or "").strip().casefold()


def _country(value: str | None) -> str:
    return _norm(geo.canonical(value))


def _label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def is_excluded(s: Signals) -> bool:
    return s.status in EXCLUDED_STATUSES


def never_answered(s: Signals) -> bool:
    """You wrote to them and they never wrote back ("contacted" is that same state, from outreach)."""
    return not s.messages_received and (s.messages_sent > 0 or s.status == "contacted")


def target_countries(weights: Mapping[str, Any], prefs: Preferences) -> tuple[str, ...]:
    return prefs.countries or tuple(weights.get("default_countries") or ())


def inputs_hash(weights: Mapping[str, Any], prefs: Preferences, s: Signals, today: date) -> str:
    """Changes only when something the score depends on changes. Relationship recency depends on the month."""
    payload = {
        "engine": ENGINE_VERSION,
        "weights": weights,
        "prefs": asdict(prefs),
        "signals": asdict(s),
        "month": today.strftime("%Y-%m"),
    }
    raw = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _clamp(n: float) -> int:
    return max(0, min(100, round(n)))


def _fit(w: Mapping[str, Any], prefs: Preferences, s: Signals, out: list[Factor], missing: list[str]) -> None:
    cats = w["categories"]
    known = [c for c in s.categories if c != "unknown"]
    if known:
        best = max(known, key=lambda c: cats.get(c, cats.get("_other", 0)))
        pts = cats.get(best, cats.get("_other", 0))
        if pts >= 30:
            out.append(Factor("fit", f"Role category: {_label(best)}", pts, "category"))
        else:
            out.append(
                Factor(
                    "fit",
                    f"Role category ({_label(best)}) isn't a strong match for this objective",
                    0,
                    "category",
                )
            )
            if pts:
                out.append(Factor("fit", f"Role category: {_label(best)}", pts, "category"))
    else:
        missing.append("role category")

    if s.position:
        for kw in w.get("keywords", ()):
            if re.search(kw["pattern"], s.position, re.IGNORECASE):
                out.append(Factor("fit", kw["label"], int(kw["points"]), "position"))
    else:
        missing.append("position")

    targets = {_country(c) for c in target_countries(w, prefs)}
    if targets:
        if s.country:
            if _country(s.country) in targets:
                out.append(
                    Factor("fit", f"Lives in {s.country}, one of your target countries", 15, "country")
                )
            else:
                out.append(
                    Factor("fit", f"Lives in {s.country}, outside your target countries", -15, "country")
                )
        else:
            missing.append("country")
        # The company's headquarters says nothing about where the person lives; it's its own, smaller signal.
        if s.company_hq_country and _country(s.company_hq_country) in targets:
            out.append(
                Factor("fit", f"Company is headquartered in {s.company_hq_country}", 10, "company hq country")
            )

    if prefs.industries:
        wanted = {_norm(i) for i in prefs.industries}
        if s.company_industry:
            if _norm(s.company_industry) in wanted:
                out.append(Factor("fit", f"Company industry: {s.company_industry}", 10, "company industry"))
            else:
                out.append(
                    Factor(
                        "fit",
                        f"Company industry ({s.company_industry}) isn't one you picked",
                        -5,
                        "company industry",
                    )
                )
        else:
            missing.append("company industry")

    types = [t for t in prefs.company_types if t != "any"]
    if types:
        if s.company_size_band:
            if any(s.company_size_band in COMPANY_TYPE_SIZES.get(t, ()) for t in types):
                out.append(
                    Factor(
                        "fit",
                        f"Company size ({s.company_size_band}) matches the company types you picked",
                        10,
                        "company size",
                    )
                )
            else:
                out.append(
                    Factor(
                        "fit",
                        f"Company size ({s.company_size_band}) doesn't match the company types you picked",
                        -5,
                        "company size",
                    )
                )
        else:
            missing.append("company size")


def _opportunity(w: Mapping[str, Any], s: Signals, out: list[Factor]) -> None:
    pts = int(w["seniority"].get(s.seniority, w["seniority"].get("unknown", 0)))
    if s.seniority == "unknown":
        out.append(Factor("opportunity", "Seniority unknown", pts, "seniority"))
    elif pts >= 50:
        out.append(Factor("opportunity", f"Seniority: {_label(s.seniority)}", pts, "seniority"))
    else:
        out.append(
            Factor(
                "opportunity",
                f"Seniority ({_label(s.seniority)}) means less influence for this objective",
                pts,
                "seniority",
            )
        )
    if not s.company_name:
        out.append(Factor("opportunity", "No current company listed", -20, "company"))


def _relationship(s: Signals, today: date, out: list[Factor]) -> None:
    if s.messages_received:
        out.append(
            Factor(
                "relationship",
                f"They've written to you ({_count(s.messages_received, 'message')})",
                50,
                "messages",
            )
        )
    elif never_answered(s):
        out.append(Factor("relationship", "They haven't answered your message", -50, "messages"))
    else:
        out.append(Factor("relationship", "You haven't talked yet", 0, "messages"))
    if s.last_message_at and s.messages_received:
        days = (today - s.last_message_at.date()).days
        if days <= 90:
            out.append(Factor("relationship", "Talked in the last 3 months", 20, "last message"))
        elif days <= 365:
            out.append(Factor("relationship", "Talked in the last year", 10, "last message"))
    if s.status == "in_conversation":
        out.append(Factor("relationship", "Marked as in conversation", 15, "status"))
    if s.connected_on:
        if (today - s.connected_on).days <= 365:
            out.append(Factor("relationship", "Connected in the last year", 15, "connected on"))
        else:
            out.append(Factor("relationship", f"Connected since {s.connected_on.year}", 5, "connected on"))


def _evidence(s: Signals, out: list[Factor]) -> int:
    """How much of what the score uses is known. Returns the evidence dimension, 0-100."""
    total = 0
    checks = [
        (bool(s.position), 30, "Current position known", "position"),
        (bool(s.company_name), 20, "Current company known", "company"),
        (any(c != "unknown" for c in s.categories), 20, "Role category known", "category"),
        (s.seniority != "unknown", 10, "Seniority known", "seniority"),
        (bool(s.country), 10, "Country known", "country"),
        (bool(s.email), 5, "Email address on file", "email"),
        (bool(s.company_industry), 5, "Company industry known", "company industry"),
    ]
    for ok, pts, label, evidence in checks:
        if ok:
            total += pts
            out.append(Factor("evidence", label, pts, evidence))
    sure = [f for f in ("position", "company", "country") if s.field_status.get(f) in _SURE]
    if sure:
        out.append(Factor("evidence", f"Verified: {', '.join(sure)}", 0, "verification"))
    conflicting = [f for f, state in s.field_status.items() if state == "conflicting"]
    if conflicting:
        total -= 15
        out.append(
            Factor(
                "evidence", f"Conflicting information: {', '.join(sorted(conflicting))}", -15, "verification"
            )
        )
    return _clamp(total)


def _confidence(evidence: int, s: Signals) -> str:
    """High needs plenty of evidence and at least one verified fact; imported-only data tops out at medium."""
    if any(state == "conflicting" for state in s.field_status.values()):
        return "low"
    if evidence < 40:
        return "low"
    verified = any(s.field_status.get(f) in _SURE for f in ("position", "company"))
    return "high" if evidence >= 70 and verified else "medium"


def recommend(s: Signals, confidence: str, today: date, objective_label: str) -> str:
    """One next step, for you to decide on. ConnectIQ never contacts anyone itself."""
    if is_excluded(s):
        return "Don't contact: you marked this person as not to be contacted."
    if s.messages_received and s.last_reply_at and s.last_message_at and s.last_reply_at >= s.last_message_at:
        return f"Reply: their message from {s.last_reply_at.date().isoformat()} is the latest in your conversation."
    if never_answered(s):
        return "Don't write again: they haven't answered your message."
    if s.last_message_at:
        return (
            f"You wrote last, on {s.last_message_at.date().isoformat()}: write again only with a real reason."
        )
    if confidence == "low":
        return "Check their current role and location before reaching out."
    return f"Reach out with a short personal note about {objective_label.lower()}."


def score(
    weights: Mapping[str, Any], prefs: Preferences, s: Signals, today: date, objective_label: str
) -> Result:
    factors: list[Factor] = []
    missing: list[str] = []
    _fit(weights, prefs, s, factors, missing)
    _opportunity(weights, s, factors)
    _relationship(s, today, factors)
    evidence = _evidence(s, factors)
    if not s.company_name:
        missing.append("company")
    if not s.email:
        missing.append("email")

    dims = {d: 0 for d in DIMENSIONS}
    role = 0
    for f in factors:
        if f.dimension == "fit" and f.evidence in ROLE_EVIDENCE:
            role += f.points
        elif f.dimension != "evidence":
            dims[f.dimension] += f.points
    # The role match fills at most ROLE_CAP of fit, so your location, industry and company-size preferences
    # can still move someone up or down even when their role is a perfect match.
    dims["fit"] += min(role, ROLE_CAP)
    dims = {d: _clamp(v) for d, v in dims.items()}
    dims["evidence"] = evidence

    w = weights["dimensions"]
    total = _clamp(sum(w[d] * dims[d] for d in DIMENSIONS))
    confidence = _confidence(evidence, s)
    missing = list(dict.fromkeys(missing))  # stable order, no repeats
    return Result(
        score=total,
        dimensions=dims,
        positives=[f for f in factors if f.points > 0],
        negatives=[f for f in factors if f.points < 0 or (f.points == 0 and f.dimension != "evidence")],
        missing=missing,
        confidence=confidence,
        recommended_action=recommend(s, confidence, today, objective_label),
        inputs_hash=inputs_hash(weights, prefs, s, today),
    )

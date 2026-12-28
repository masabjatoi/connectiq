"""A founder's score out of 100, from eight parts that each say why. Pure: the same inputs give the same score.

Being a founder earns nothing by itself. Without research there is no tier, because a low score would then only mean
"nobody has looked". How well you know someone is worth 5 of the 100 points and is also shown on its own, so a warm
relationship can't hide a weak opportunity, or the other way round.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

TIERS = {1: "Strong opportunity", 2: "Good potential", 3: "Worth developing", 4: "Low relevance now"}


@dataclass(frozen=True)
class FindingIn:
    id: str
    topic: str
    sourced: bool  # a fact with a page (or your own knowledge) behind it
    happened_on: date | None = None


@dataclass(frozen=True)
class IdeaIn:
    kind: str
    value_fit: int
    skill_fit: int
    finding_ids: tuple[str, ...] = ()
    both_gain: bool = False
    effort_hours: int | None = None


@dataclass(frozen=True)
class Relationship:
    connected: bool = False
    sent: int = 0
    received: int = 0
    last_reply: date | None = None
    interested: bool = False


@dataclass(frozen=True)
class Inputs:
    segment: str
    research_status: str
    startup: bool = False
    findings: Sequence[FindingIn] = field(default_factory=tuple)
    ideas: Sequence[IdeaIn] = field(default_factory=tuple)
    relationship: Relationship = Relationship()


@dataclass(frozen=True)
class Score:
    total: int
    opportunity: int
    relationship: int
    tier: int | None
    detail: list[dict[str, Any]]


def relationship_strength(r: Relationship, today: date) -> tuple[int, str]:
    """0 to 100, and one line on why."""
    if not r.connected:
        return 0, "Not connected yet."
    if not r.received:
        if r.sent:
            return 10, "Connected. You wrote and they haven't answered."
        return 20, "Connected, but you have never talked."
    points, why = 50, "You have talked before"
    if r.last_reply is not None:
        days = (today - r.last_reply).days
        points += 30 if days <= 90 else 20 if days <= 365 else 5
        why += f", last on {r.last_reply.day} {r.last_reply:%b %Y}"
    points += min(r.received, 5) * 2
    if r.interested:
        points += 10
        why += ", and they showed interest"
    return min(points, 100), why + "."


def _idea_points(i: IdeaIn, facts: set[str]) -> tuple[int, int, int, int]:
    """(business, skills, evidence, how many sourced findings support it)."""
    backed = len(set(i.finding_ids) & facts)
    return (
        {1: 5, 2: 10, 3: 15}[i.value_fit],
        {1: 5, 2: 10, 3: 15}[i.skill_fit],
        {0: 0, 1: 10, 2: 15}.get(backed, 20),
        backed,
    )


def score(x: Inputs, today: date) -> Score:
    facts = {f.id for f in x.findings if f.sourced}
    best = max((_idea_points(i, facts) for i in x.ideas), key=lambda p: (sum(p[:3]), p), default=(0, 0, 0, 0))
    business, skills, evidence, backed = best
    detail: list[dict[str, Any]] = []

    def part(key: str, label: str, points: int, most: int, why: str) -> None:
        detail.append({"key": key, "label": label, "points": points, "max": most, "why": why})

    none = "No idea written yet."
    words = {1: "weak", 2: "fair", 3: "strong"}
    part(
        "business",
        "Business relevance",
        business + (5 if x.startup else 0),
        20,
        (
            f"The best idea is a {words[business // 5]} match for a real need of the business."
            if business
            else none
        )
        + (" It's a startup with its own product." if x.startup else ""),
    )
    part(
        "skills",
        "Technical match",
        skills,
        15,
        f"What you do is a {words[skills // 5]} match for that idea." if skills else none,
    )
    part(
        "evidence",
        "Evidence for the opportunity",
        evidence,
        20,
        f"{backed} sourced finding{'' if backed == 1 else 's'} behind it."
        if backed
        else "No sourced finding behind it yet."
        if x.ideas
        else none,
    )

    moves = [f for f in x.findings if f.topic == "momentum" and f.sourced]
    ages = [(today - f.happened_on).days for f in moves if f.happened_on is not None]
    if ages and min(ages) <= 183:
        part(
            "momentum",
            "Company activity",
            10,
            10,
            "A dated launch, hire or announcement in the last six months.",
        )
    elif ages and min(ages) <= 365:
        part("momentum", "Company activity", 7, 10, "A dated launch, hire or announcement in the last year.")
    elif moves:
        part("momentum", "Company activity", 4, 10, "Signs of activity, but not recent or not dated.")
    else:
        part("momentum", "Company activity", 0, 10, "No sourced sign of recent activity.")

    place, why_place = {
        "pakistan": (10, "Based in Pakistan, one of your two focus areas."),
        "england": (10, "Based in England, one of your two focus areas."),
        "uk_other": (7, "Based in the UK, outside England."),
        "uk_unknown": (7, "Based in the UK; which nation isn't known."),
        "international": (4, "Outside your two focus areas."),
    }.get(x.segment, (0, "Where they're based isn't known."))
    part("place", "Location", place, 10, why_place)

    mutual = (5 if any(i.both_gain for i in x.ideas) else 0) + (
        5 if any(i.effort_hours is not None and i.effort_hours <= 16 for i in x.ideas) else 0
    )
    part(
        "mutual",
        "Room to work together",
        mutual,
        10,
        {
            0: "No idea yet that helps both sides or can start small.",
            5: "Helps both sides, or can start small, but not both.",
            10: "Helps both sides and can start with a small experiment.",
        }[mutual],
    )

    topics = len({f.topic for f in x.findings if f.sourced})
    part(
        "research",
        "Strength of the research",
        min(topics, 10),
        10,
        f"Sourced findings on {topics} topic{'' if topics == 1 else 's'}."
        if topics
        else "Nothing sourced yet.",
    )
    strength, why_rel = relationship_strength(x.relationship, today)
    part("relationship", "Relationship", round(strength / 20), 5, why_rel)

    total = sum(int(d["points"]) for d in detail)
    opportunity = round((total - round(strength / 20)) / 95 * 100)
    tier = None
    if x.research_status == "done":
        # The top tier needs an idea that rests on something sourced, however good the rest looks.
        tier = 1 if total >= 70 and backed else 2 if total >= 50 else 3 if total >= 30 else 4
    return Score(total, opportunity, strength, tier, detail)

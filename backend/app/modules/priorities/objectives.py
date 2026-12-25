"""The built-in daily objectives and their scoring weights (version 1).

Weights are data: the first time an objective is used, these become version 1 of its scoring model for that user.
A version is never edited once stored; new weights make a new version. Points are on a 0-100 scale per dimension.

Dimensions (each signal belongs to exactly one, so nothing is counted twice):
- fit: how well the person's role matches the objective (category, title keywords, target country / industry).
- opportunity: how much the person could help (seniority, a current company, still in your network).
- relationship: what you already have with them (replies, messages, how recently you connected).
- evidence: how much of what the score uses is actually known, and how sure it is.
"""

from dataclasses import dataclass
from typing import Any

CATEGORY_KEYS = (
    "technology",
    "hr_recruitment",
    "founder",
    "c_level",
    "consulting",
    "operations",
    "student",
    "sales_bd",
    "education_research",
    "marketing",
    "product_design",
    "finance",
    "other",
    "unknown",
)
SENIORITY_KEYS = ("executive", "director", "senior", "mid", "entry", "unknown")
WORK_ARRANGEMENTS = ("remote", "hybrid", "on_site", "any")
COMPANY_TYPES = ("startup", "small_business", "mid_size", "enterprise", "agency", "any")

_HIRING_SENIORITY = {"executive": 100, "director": 90, "senior": 70, "mid": 40, "entry": 15, "unknown": 30}
_JOB_CATEGORIES = {
    "hr_recruitment": 100,
    "founder": 80,
    "c_level": 80,
    "technology": 50,
    "product_design": 40,
    "operations": 30,
    "consulting": 30,
    "_other": 10,
}
_HIRING_WORDS = {
    "pattern": r"\b(hiring|talent|recruit\w*|headhunt\w*)\b",
    "points": 20,
    "label": "Title mentions hiring",
}
_REMOTE_WORDS = {
    "pattern": r"\b(remote|distributed|work from home)\b",
    "points": 20,
    "label": "Title mentions remote work",
}
_JOB_CANDIDATES = {
    "categories": ["hr_recruitment", "founder", "c_level", "technology", "product_design"],
    "seniority": ["executive", "director"],
    "position_pattern": r"(hiring|talent|recruit)",
}


@dataclass(frozen=True)
class Objective:
    key: str
    label: str
    description: str
    weights: dict[str, Any]


def _model(
    dimensions: dict[str, float],
    categories: dict[str, int],
    seniority: dict[str, int],
    keywords: list[dict[str, Any]],
    candidates: dict[str, Any],
    default_countries: list[str] | None = None,
) -> dict[str, Any]:
    assert abs(sum(dimensions.values()) - 1.0) < 1e-9, dimensions
    return {
        "dimensions": dimensions,
        "categories": categories,
        "seniority": seniority,
        "keywords": keywords,
        "candidates": candidates,
        "default_countries": default_countries or [],
    }


_JOBS = {"fit": 0.4, "opportunity": 0.3, "relationship": 0.2, "evidence": 0.1}

OBJECTIVES: tuple[Objective, ...] = (
    Objective(
        "remote_jobs_pakistan",
        "Remote jobs in Pakistan",
        "People who hire, or can point you to remote roles open to candidates in Pakistan.",
        _model(
            _JOBS,
            _JOB_CATEGORIES,
            _HIRING_SENIORITY,
            [_HIRING_WORDS, _REMOTE_WORDS],
            _JOB_CANDIDATES,
            ["Pakistan"],
        ),
    ),
    Objective(
        "international_remote_jobs",
        "International remote jobs",
        "People who hire for remote roles open internationally.",
        _model(
            _JOBS,
            _JOB_CATEGORIES,
            _HIRING_SENIORITY,
            [_HIRING_WORDS, {**_REMOTE_WORDS, "points": 30}],
            _JOB_CANDIDATES,
        ),
    ),
    Objective(
        "full_time_jobs",
        "Full-time employment",
        "Recruiters, hiring managers and leaders at companies that could employ you full time.",
        _model(_JOBS, _JOB_CATEGORIES, _HIRING_SENIORITY, [_HIRING_WORDS], _JOB_CANDIDATES),
    ),
    Objective(
        "part_time_jobs",
        "Part-time employment",
        "People who could offer part-time roles.",
        _model(
            _JOBS,
            _JOB_CATEGORIES,
            _HIRING_SENIORITY,
            [
                _HIRING_WORDS,
                {
                    "pattern": r"\b(part[- ]time|freelanc\w*|contract\w*)\b",
                    "points": 20,
                    "label": "Title mentions part-time or contract work",
                },
            ],
            _JOB_CANDIDATES,
        ),
    ),
    Objective(
        "freelance_contract",
        "Freelance and contract work",
        "Founders, leaders and agencies who buy freelance or contract work.",
        _model(
            {"fit": 0.4, "opportunity": 0.3, "relationship": 0.2, "evidence": 0.1},
            {
                "founder": 100,
                "c_level": 80,
                "consulting": 70,
                "product_design": 50,
                "marketing": 40,
                "sales_bd": 40,
                "technology": 40,
                "_other": 10,
            },
            {"executive": 100, "director": 85, "senior": 60, "mid": 35, "entry": 10, "unknown": 30},
            [
                {
                    "pattern": r"\b(freelanc\w*|contract\w*|agency|outsourc\w*)\b",
                    "points": 20,
                    "label": "Title mentions freelance, contract or agency work",
                }
            ],
            {
                "categories": ["founder", "c_level", "consulting", "product_design", "marketing", "sales_bd"],
                "seniority": ["executive", "director"],
            },
        ),
    ),
    Objective(
        "founders",
        "Connect with startup founders",
        "Founders and co-founders worth knowing.",
        _model(
            {"fit": 0.5, "opportunity": 0.2, "relationship": 0.2, "evidence": 0.1},
            {"founder": 100, "c_level": 70, "_other": 0},
            {"executive": 100, "director": 70, "senior": 50, "mid": 30, "entry": 10, "unknown": 40},
            [{"pattern": r"\b(co-?founder|founder|founding)\b", "points": 20, "label": "Title says founder"}],
            {"categories": ["founder", "c_level"], "position_pattern": r"founder|founding"},
        ),
    ),
    Objective(
        "recruiters_hiring_managers",
        "Recruiters and hiring managers",
        "People who recruit, or lead teams that hire.",
        _model(
            {"fit": 0.5, "opportunity": 0.25, "relationship": 0.15, "evidence": 0.1},
            {
                "hr_recruitment": 100,
                "c_level": 60,
                "founder": 60,
                "technology": 30,
                "product_design": 30,
                "_other": 10,
            },
            {"executive": 100, "director": 95, "senior": 75, "mid": 45, "entry": 15, "unknown": 30},
            [
                _HIRING_WORDS,
                {
                    "pattern": r"\b(head of|manager|lead|director|vp)\b",
                    "points": 10,
                    "label": "Title says they lead a team",
                },
            ],
            {
                "categories": ["hr_recruitment"],
                "seniority": ["executive", "director"],
                "position_pattern": r"(hiring|talent|recruit)",
            },
        ),
    ),
    Objective(
        "referrals",
        "Referral opportunities",
        "People inside companies who could refer you; an existing relationship matters most.",
        _model(
            {"fit": 0.3, "opportunity": 0.25, "relationship": 0.35, "evidence": 0.1},
            {
                "technology": 90,
                "product_design": 70,
                "hr_recruitment": 70,
                "c_level": 60,
                "founder": 60,
                "operations": 40,
                "_other": 20,
            },
            {"executive": 80, "director": 85, "senior": 90, "mid": 70, "entry": 30, "unknown": 30},
            [],
            {
                "categories": ["technology", "product_design", "hr_recruitment", "c_level", "founder"],
                "seniority": ["executive", "director", "senior"],
            },
        ),
    ),
    Objective(
        "consulting_clients",
        "Consulting clients",
        "Decision-makers who could hire you as a consultant.",
        _model(
            {"fit": 0.4, "opportunity": 0.35, "relationship": 0.15, "evidence": 0.1},
            {
                "founder": 100,
                "c_level": 95,
                "operations": 60,
                "product_design": 50,
                "sales_bd": 40,
                "_other": 10,
            },
            {"executive": 100, "director": 90, "senior": 55, "mid": 25, "entry": 5, "unknown": 30},
            [],
            {"categories": ["founder", "c_level", "operations"], "seniority": ["executive", "director"]},
        ),
    ),
    Objective(
        "startup_collaborators",
        "Startup collaborators",
        "Builders: founders, engineers and product people open to working together.",
        _model(
            {"fit": 0.45, "opportunity": 0.2, "relationship": 0.25, "evidence": 0.1},
            {
                "founder": 100,
                "technology": 70,
                "product_design": 70,
                "c_level": 60,
                "marketing": 40,
                "_other": 10,
            },
            {"executive": 80, "director": 75, "senior": 80, "mid": 65, "entry": 40, "unknown": 40},
            [
                {
                    "pattern": r"\b(start-?up|building|co-?founder|indie|maker)\b",
                    "points": 20,
                    "label": "Title mentions a startup or building something",
                }
            ],
            {"categories": ["founder", "technology", "product_design"]},
        ),
    ),
    Objective(
        "follow_up_existing",
        "Answer people you already talk to",
        "People who have written to you before, starting with those waiting for your answer.",
        _model(
            {"fit": 0.15, "opportunity": 0.15, "relationship": 0.6, "evidence": 0.1},
            {"hr_recruitment": 80, "founder": 80, "c_level": 80, "technology": 60, "_other": 40},
            {"executive": 90, "director": 85, "senior": 70, "mid": 55, "entry": 40, "unknown": 40},
            [],
            {"require_conversation": True},
        ),
    ),
    Objective(
        "expand_network",
        "Expand your professional network",
        "Relevant people you haven't talked to yet.",
        _model(
            {"fit": 0.45, "opportunity": 0.4, "relationship": 0.0, "evidence": 0.15},
            {
                "founder": 90,
                "c_level": 90,
                "hr_recruitment": 80,
                "technology": 70,
                "product_design": 70,
                "consulting": 50,
                "_other": 30,
            },
            {"executive": 100, "director": 90, "senior": 75, "mid": 55, "entry": 30, "unknown": 30},
            [],
            {"require_no_conversation": True},
        ),
    ),
)

BY_KEY = {o.key: o for o in OBJECTIVES}
OBJECTIVE_KEYS = tuple(BY_KEY)
DIMENSIONS = ("fit", "opportunity", "relationship", "evidence")

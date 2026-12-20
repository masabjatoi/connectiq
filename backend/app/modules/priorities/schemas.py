import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core import countries
from app.modules.priorities.models import ContactScore, DailyObjective, ScoreRun, ScoringModel
from app.modules.priorities.objectives import COMPANY_TYPES, OBJECTIVE_KEYS, Objective

ObjectiveKey = Literal[OBJECTIVE_KEYS]  # type: ignore[valid-type]
WorkArrangement = Literal["remote", "hybrid", "on_site", "any"]
CompanyType = Literal[COMPANY_TYPES]  # type: ignore[valid-type]


def _clean(values: list[str]) -> list[str]:
    seen: list[str] = []
    for v in values:
        v = v.strip()
        if v and v.casefold() not in {s.casefold() for s in seen}:
            seen.append(v[:80])
    return seen


class ObjectiveOut(BaseModel):
    key: str
    label: str
    description: str
    default_countries: list[str]
    current_version: int | None
    last_run_at: datetime | None

    @classmethod
    def build(cls, o: Objective, version: int | None, last_run_at: datetime | None) -> "ObjectiveOut":
        return cls(
            key=o.key,
            label=o.label,
            description=o.description,
            default_countries=list(o.weights.get("default_countries") or []),
            current_version=version,
            last_run_at=last_run_at,
        )


class DayIn(BaseModel):
    primary_objective: ObjectiveKey
    secondary_objective: ObjectiveKey | None = None
    countries: list[str] = Field(default_factory=list, max_length=30)
    industries: list[str] = Field(default_factory=list, max_length=30)
    company_types: list[CompanyType] = Field(default_factory=list, max_length=len(COMPANY_TYPES))
    work_arrangement: WorkArrangement | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("countries", "industries")
    @classmethod
    def clean(cls, v: list[str]) -> list[str]:
        return _clean(v)

    @field_validator("countries")
    @classmethod
    def standard(cls, v: list[str]) -> list[str]:
        """Target countries by their standard names ("PK" -> "Pakistan"); a value that isn't one is refused."""
        named = [countries.normalize(c) for c in v]
        unknown = [c for c, n in zip(v, named, strict=True) if n is None]
        if unknown:
            raise ValueError(f"not a country: {', '.join(unknown)}")
        return list(dict.fromkeys(n for n in named if n))


class DayOut(BaseModel):
    id: uuid.UUID
    for_date: date
    primary_objective: str
    secondary_objective: str | None
    countries: list[str]
    industries: list[str]
    company_types: list[str]
    work_arrangement: str | None
    notes: str | None
    updated_at: datetime

    @classmethod
    def build(cls, d: DailyObjective) -> "DayOut":
        return cls(
            id=d.id,
            for_date=d.for_date,
            primary_objective=d.primary_objective,
            secondary_objective=d.secondary_objective,
            countries=list(d.countries),
            industries=list(d.industries),
            company_types=list(d.company_types),
            work_arrangement=d.work_arrangement,
            notes=d.notes,
            updated_at=d.updated_at,
        )


class TodayOut(BaseModel):
    date: date
    objective: DayOut | None
    # The most recent earlier day you set, offered as a starting point when today has none.
    previous: DayOut | None


class RunIn(BaseModel):
    date: date


class RunOut(BaseModel):
    id: uuid.UUID
    objective_key: str
    model_version: int
    engine_version: int
    preferences: dict[str, Any]
    candidates: int
    rescored: int
    unchanged: int
    dropped: int
    started_at: datetime
    finished_at: datetime

    @classmethod
    def build(cls, r: ScoreRun, m: ScoringModel) -> "RunOut":
        return cls(
            id=r.id,
            objective_key=m.objective_key,
            model_version=m.version,
            engine_version=r.engine_version,
            preferences=r.preferences,
            candidates=r.candidates,
            rescored=r.rescored,
            unchanged=r.unchanged,
            dropped=r.dropped,
            started_at=r.started_at,
            finished_at=r.finished_at,
        )


class FactorOut(BaseModel):
    dimension: str
    label: str
    points: int
    evidence: str


class ScoreOut(BaseModel):
    objective_key: str
    model_version: int
    score: int
    dimensions: dict[str, int]
    positives: list[FactorOut]
    negatives: list[FactorOut]
    missing: list[str]
    confidence: str
    recommended_action: str
    computed_at: datetime

    @classmethod
    def build(cls, s: ContactScore, m: ScoringModel) -> "ScoreOut":
        return cls(
            objective_key=m.objective_key,
            model_version=m.version,
            score=s.score,
            dimensions=s.dimensions,
            positives=[FactorOut(**f) for f in s.factors.get("positives", [])],
            negatives=[FactorOut(**f) for f in s.factors.get("negatives", [])],
            missing=list(s.missing),
            confidence=s.confidence,
            recommended_action=s.recommended_action,
            computed_at=s.computed_at,
        )


class RankedContact(BaseModel):
    contact_id: uuid.UUID
    full_name: str | None
    position: str | None
    company_name: str | None
    country: str | None
    profile_url: str | None
    email: str | None
    status: str | None
    messages_sent: int
    messages_received: int
    last_message_at: datetime | None
    score: ScoreOut
    feedback: str | None = None  # your judgment for this objective: relevant | not_relevant


class FeedbackIn(BaseModel):
    label: Literal["relevant", "not_relevant"] | None  # None removes your judgment


class AtKOut(BaseModel):
    k: int
    judged: int
    relevant: int
    precision: float | None
    recall: float | None
    ndcg: float | None


class EvaluationOut(BaseModel):
    objective: str
    model_version: int | None
    ranked: int
    judged: int
    relevant: int
    enough: bool
    min_judged: int
    at: list[AtKOut]
    outcomes: dict[str, int]
    by_version: list[dict[str, int | None]]


class RankingOut(BaseModel):
    objective_key: str
    model_version: int | None
    last_run: RunOut | None
    missing_counts: dict[str, int]
    items: list[RankedContact]
    total: int
    page: int
    page_size: int


class ContactScoresOut(BaseModel):
    current: list[ScoreOut]
    history: list[ScoreOut]


class ModelOut(BaseModel):
    objective_key: str
    version: int
    weights: dict[str, Any]
    note: str | None
    created_at: datetime

    @classmethod
    def build(cls, m: ScoringModel) -> "ModelOut":
        return cls(
            objective_key=m.objective_key,
            version=m.version,
            weights=m.weights,
            note=m.note,
            created_at=m.created_at,
        )


class ModelIn(BaseModel):
    weights: dict[str, Any]
    note: str | None = Field(default=None, max_length=500)

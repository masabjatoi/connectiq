import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core import countries
from app.modules.career.models import (
    ARRANGEMENTS,
    ITEM_KIND_KEYS,
    KIND_KEYS,
    METHOD_KEYS,
    STAGE_OUTCOMES,
    STATUS_KEYS,
    InterviewStage,
    Opportunity,
    ResumeVersion,
    SavedItem,
)

Kind = Literal[KIND_KEYS]  # type: ignore[valid-type]
Status = Literal[STATUS_KEYS]  # type: ignore[valid-type]
Method = Literal[METHOD_KEYS]  # type: ignore[valid-type]
Arrangement = Literal[ARRANGEMENTS]  # type: ignore[valid-type]
Outcome = Literal[STAGE_OUTCOMES]  # type: ignore[valid-type]
ItemKind = Literal[ITEM_KIND_KEYS]  # type: ignore[valid-type]


def _text(v: Any) -> Any:
    if isinstance(v, str):
        v = v.replace("\r\n", "\n").strip()
        return v or None
    return v


def _url(v: Any) -> Any:
    v = _text(v)
    if v is not None and not str(v).lower().startswith(("https://", "http://")):
        raise ValueError("Links must start with https:// or http://")
    return v


class _Clean(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return _text(v)


# --- Resumes ---


class ResumeIn(_Clean):
    name: str = Field(min_length=1, max_length=120)
    target_role: str | None = Field(None, max_length=200)
    link: str | None = Field(None, max_length=2000)
    notes: str | None = Field(None, max_length=4000)
    is_default: bool = False

    _link = field_validator("link", mode="after")(lambda v: _url(v))


class ResumeUpdate(_Clean):
    name: str | None = Field(None, min_length=1, max_length=120)
    target_role: str | None = Field(None, max_length=200)
    link: str | None = Field(None, max_length=2000)
    notes: str | None = Field(None, max_length=4000)
    is_default: bool | None = None

    _link = field_validator("link", mode="after")(lambda v: _url(v))


class ResumeOut(BaseModel):
    id: uuid.UUID
    name: str
    target_role: str | None
    link: str | None
    notes: str | None
    is_default: bool
    source: str
    used_by: int

    @classmethod
    def build(cls, r: ResumeVersion, used_by: int = 0) -> "ResumeOut":
        return cls(
            id=r.id,
            name=r.name,
            target_role=r.target_role,
            link=r.link,
            notes=r.notes,
            is_default=r.is_default,
            source=r.source,
            used_by=used_by,
        )


# --- Opportunities ---


class _OpportunityFields(_Clean):
    @field_validator("country")
    @classmethod
    def _country(cls, v: str | None) -> str | None:
        # A country is stored by its standard name ("UAE" -> "United Arab Emirates"); a region such as
        # "Europe" or "Remote" stays as you wrote it.
        return (countries.normalize(v) or v) if v else v

    kind: Kind | None = None
    title: str | None = Field(None, min_length=1, max_length=300)
    company_name: str | None = Field(None, max_length=200)
    contact_id: uuid.UUID | None = None
    country: str | None = Field(None, max_length=100)
    work_arrangement: Arrangement | None = None
    source_url: str | None = Field(None, max_length=2000)
    status: Status | None = None
    application_method: Method | None = None
    resume_version_id: uuid.UUID | None = None
    discovered_on: date | None = None
    applied_on: date | None = None
    deadline: date | None = None
    next_action: str | None = Field(None, max_length=500)
    next_action_on: date | None = None
    notes: str | None = Field(None, max_length=8000)

    _source = field_validator("source_url", mode="after")(lambda v: _url(v))


class OpportunityIn(_OpportunityFields):
    title: str = Field(min_length=1, max_length=300)


class OpportunityUpdate(_OpportunityFields):
    pass


class StageIn(_Clean):
    name: str = Field(min_length=1, max_length=120)
    scheduled_at: datetime | None = None
    outcome: Outcome = "scheduled"
    notes: str | None = Field(None, max_length=4000)


class StageUpdate(_Clean):
    name: str | None = Field(None, min_length=1, max_length=120)
    scheduled_at: datetime | None = None
    outcome: Outcome | None = None
    notes: str | None = Field(None, max_length=4000)


class StageOut(BaseModel):
    id: uuid.UUID
    position: int
    name: str
    scheduled_at: datetime | None
    outcome: str
    notes: str | None

    @classmethod
    def build(cls, s: InterviewStage) -> "StageOut":
        return cls(
            id=s.id,
            position=s.position,
            name=s.name,
            scheduled_at=s.scheduled_at,
            outcome=s.outcome,
            notes=s.notes,
        )


class Ref(BaseModel):
    id: uuid.UUID
    name: str


class OpportunityOut(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    company_name: str | None
    company: Ref | None
    contact: Ref | None
    country: str | None
    work_arrangement: str
    source_url: str | None
    status: str
    application_method: str | None
    resume: Ref | None
    discovered_on: date | None
    applied_on: date | None
    deadline: date | None
    next_action: str | None
    next_action_on: date | None
    overdue: bool
    notes: str | None
    source: str
    stages: list[StageOut] = []
    outreach_count: int = 0
    created_at: datetime
    updated_at: datetime


class OpportunityPage(BaseModel):
    items: list[OpportunityOut]
    total: int
    page: int
    page_size: int
    counts: dict[str, int]


class OptionOut(BaseModel):
    key: str
    label: str


class CareerOptions(BaseModel):
    kinds: list[OptionOut]
    statuses: list[OptionOut]
    closed_statuses: list[str]
    methods: list[OptionOut]
    arrangements: list[str]
    stage_outcomes: list[str]
    item_kinds: list[OptionOut]


# --- Saved items ---


class _ItemFields(_Clean):
    kind: ItemKind | None = None
    title: str | None = Field(None, max_length=300)
    url: str | None = Field(None, max_length=2000)
    author: str | None = Field(None, max_length=200)
    summary: str | None = Field(None, max_length=8000)
    notes: str | None = Field(None, max_length=8000)
    saved_at: datetime | None = None
    contact_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None

    _u = field_validator("url", mode="after")(lambda v: _url(v))


class ItemIn(_ItemFields):
    kind: ItemKind = "post"


class ItemUpdate(_ItemFields):
    pass


class MediaRef(BaseModel):
    id: uuid.UUID
    role: str  # avatar | image | link


class PostsStatus(BaseModel):
    """Whether your saved posts' text and pictures have been collected."""

    missing: int
    ready: bool
    run_id: uuid.UUID | None


class ItemOut(BaseModel):
    id: uuid.UUID
    kind: str
    title: str | None
    url: str | None
    author: str | None
    summary: str | None
    notes: str | None
    saved_at: datetime | None
    source: str
    contact: Ref | None
    company: Ref | None
    opportunity: Ref | None
    data: dict[str, Any]
    body: str | None  # a LinkedIn post's own text
    content_status: str | None  # null: not looked up yet
    media: list[MediaRef]
    created_at: datetime

    @classmethod
    def build(
        cls,
        i: SavedItem,
        refs: dict[str, dict[uuid.UUID, str]],
        media: dict[uuid.UUID, list[MediaRef]] | None = None,
    ) -> "ItemOut":
        def ref(kind: str, id_: uuid.UUID | None) -> Ref | None:
            return Ref(id=id_, name=refs[kind].get(id_, "")) if id_ else None

        return cls(
            id=i.id,
            kind=i.kind,
            title=i.title,
            url=i.url,
            author=i.author,
            summary=i.summary,
            notes=i.notes,
            saved_at=i.saved_at,
            source=i.source,
            contact=ref("contact", i.contact_id),
            company=ref("company", i.company_id),
            opportunity=ref("opportunity", i.opportunity_id),
            data=i.data or {},
            body=i.body,
            content_status=i.content_status,
            media=(media or {}).get(i.id, []),
            created_at=i.created_at,
        )


class ItemPage(BaseModel):
    items: list[ItemOut]
    total: int
    page: int
    page_size: int


def opportunity_out(
    o: Opportunity,
    today: date,
    refs: dict[str, dict[uuid.UUID, str]],
    stages: list[InterviewStage] | None = None,
    outreach_count: int = 0,
) -> OpportunityOut:
    from app.modules.career.models import CLOSED

    def ref(kind: str, id_: uuid.UUID | None) -> Ref | None:
        return Ref(id=id_, name=refs[kind].get(id_, "")) if id_ else None

    return OpportunityOut(
        id=o.id,
        kind=o.kind,
        title=o.title,
        company_name=o.company_name,
        company=ref("company", o.company_id),
        contact=ref("contact", o.contact_id),
        country=o.country,
        work_arrangement=o.work_arrangement,
        source_url=o.source_url,
        status=o.status,
        application_method=o.application_method,
        resume=ref("resume", o.resume_version_id),
        discovered_on=o.discovered_on,
        applied_on=o.applied_on,
        deadline=o.deadline,
        next_action=o.next_action,
        next_action_on=o.next_action_on,
        overdue=bool(o.next_action_on and o.next_action_on < today and o.status not in CLOSED),
        notes=o.notes,
        source=o.source,
        stages=[StageOut.build(s) for s in stages or []],
        outreach_count=outreach_count,
        created_at=o.created_at,
        updated_at=o.updated_at,
    )

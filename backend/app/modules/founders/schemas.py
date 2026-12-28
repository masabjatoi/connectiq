"""API contracts for founder intelligence."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.contacts.service import standard_country
from app.modules.enrichment import geo
from app.modules.founders import models as m
from app.modules.founders import places

_ROLES = m.keys(m.ROLES)
_PIPELINE = m.keys(m.PIPELINE)
_COMPANY_STAGES = m.keys(m.COMPANY_STAGES)
_VENTURE_TYPES = m.keys(m.VENTURE_TYPES)
_BUSINESS_MODELS = m.keys(m.BUSINESS_MODELS)
_TOPICS = m.keys(m.TOPICS)
_SOURCE_TYPES = m.keys(m.SOURCE_TYPES)
_IDEA_KINDS = m.keys(m.IDEA_KINDS)
_IDEA_STATUSES = m.keys(m.IDEA_STATUSES)
_STRATEGIES = m.keys(m.STRATEGIES)
_SEGMENTS = m.keys(places.SEGMENTS)
_RESEARCH_STATUSES = m.keys(m.RESEARCH_STATUSES)
Status = Literal["confirmed", "claimed", "potential", "not_founder"]
Role = Literal[_ROLES]  # type: ignore[valid-type]
Stage = Literal[_PIPELINE]  # type: ignore[valid-type]
CompanyStage = Literal[_COMPANY_STAGES]  # type: ignore[valid-type]
VentureType = Literal[_VENTURE_TYPES]  # type: ignore[valid-type]
BusinessModel = Literal[_BUSINESS_MODELS]  # type: ignore[valid-type]
Topic = Literal[_TOPICS]  # type: ignore[valid-type]
SourceType = Literal[_SOURCE_TYPES]  # type: ignore[valid-type]
IdeaKind = Literal[_IDEA_KINDS]  # type: ignore[valid-type]
IdeaStatus = Literal[_IDEA_STATUSES]  # type: ignore[valid-type]
Strategy = Literal[_STRATEGIES]  # type: ignore[valid-type]
Segment = Literal[_SEGMENTS]  # type: ignore[valid-type]
ResearchStatus = Literal[_RESEARCH_STATUSES]  # type: ignore[valid-type]
Confidence = Literal["high", "medium", "low"]
Difficulty = Literal["low", "medium", "high"]


def web_address(value: str) -> str:
    """Only http(s) addresses with a real host: these become links in the page."""
    text = value.strip()
    if "://" not in text and "." in text.split("/")[0]:
        text = f"https://{text}"
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
        raise ValueError("Enter a web address such as https://example.com.")
    if parts.username or parts.password or any(c.isspace() for c in text):
        raise ValueError("Enter a web address such as https://example.com.")
    return text


Url = Annotated[str, Field(max_length=2000), AfterValidator(web_address)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Place(_In):
    country: str | None = Field(None, max_length=80)
    city: str | None = Field(None, max_length=80)

    @field_validator("country")
    @classmethod
    def _country(cls, v: str | None) -> str | None:
        return standard_country(v) if v else None

    @field_validator("city")
    @classmethod
    def _city(cls, v: str | None) -> str | None:
        return (geo.standard_city(v) or v) if v else None


class FounderIn(_Place):
    """A founder to add: one of your contacts, or someone outside your network."""

    contact_id: uuid.UUID | None = None
    name: str | None = Field(None, max_length=200)
    headline: str | None = Field(None, max_length=300)
    company_name: str | None = Field(None, max_length=200)
    profile_url: Url | None = None
    website: Url | None = None
    industry: str | None = Field(None, max_length=100)
    role: Role = "founder"
    venture_type: VentureType | None = None

    @model_validator(mode="after")
    def _who(self) -> Self:
        if self.contact_id is None and not (self.name and self.company_name):
            raise ValueError("Give a name and a company, or pick one of your contacts.")
        return self


class FounderUpdate(_Place):
    name: str | None = Field(None, max_length=200)
    headline: str | None = Field(None, max_length=300)
    company_name: str | None = Field(None, max_length=200)
    profile_url: Url | None = None
    status: Status | None = None
    status_reason: str | None = Field(None, max_length=500)
    role: Role | None = None
    website: Url | None = None
    industry: str | None = Field(None, max_length=100)
    venture_type: VentureType | None = None
    company_stage: CompanyStage | None = None
    business_model: BusinessModel | None = None
    stage: Stage | None = None
    off_limits_reason: str | None = Field(None, max_length=300)
    next_action: str | None = Field(None, max_length=500)
    next_action_on: date | None = None
    notes: str | None = Field(None, max_length=10_000)


class FindingIn(_In):
    topic: Topic
    statement: str = Field(min_length=3, max_length=1000)
    kind: Literal["fact", "inference"] = "fact"
    confidence: Confidence = "medium"
    source_url: Url | None = None
    source_type: SourceType | None = None
    excerpt: str | None = Field(None, max_length=600)
    happened_on: date | None = None

    @model_validator(mode="after")
    def _source(self) -> Self:
        if self.kind == "fact" and self.source_url is None and self.source_type != "own_knowledge":
            raise ValueError("A fact needs the page it comes from. Without one, save it as an inference.")
        return self


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic: str
    statement: str
    kind: str
    confidence: str
    source_url: str | None
    source_type: str | None
    excerpt: str | None
    happened_on: date | None
    accessed_on: date
    actor: str


class IdeaIn(_In):
    kind: IdeaKind
    title: str = Field(min_length=3, max_length=200)
    what: str = Field(min_length=3, max_length=1500)
    why_it_matters: str | None = Field(None, max_length=1000)
    evidence: str | None = Field(None, max_length=1000)
    finding_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    skills: str | None = Field(None, max_length=600)
    founder_gain: str | None = Field(None, max_length=600)
    my_gain: str | None = Field(None, max_length=600)
    experiment: str | None = Field(None, max_length=1000)
    why_they_care: str | None = Field(None, max_length=600)
    difficulty: Difficulty = "medium"
    effort_hours: int | None = Field(None, ge=1, le=200)
    value_fit: int = Field(2, ge=1, le=3)
    skill_fit: int = Field(2, ge=1, le=3)
    status: IdeaStatus = "idea"


class IdeaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    title: str
    what: str
    why_it_matters: str | None
    evidence: str | None
    finding_ids: list[str]
    skills: str | None
    founder_gain: str | None
    my_gain: str | None
    experiment: str | None
    why_they_care: str | None
    difficulty: str
    effort_hours: int | None
    value_fit: int
    skill_fit: int
    status: str
    actor: str


class Plan(_In):
    """How to approach someone. Everything here is text to review; ConnectIQ sends none of it."""

    strategy: Strategy | None = None
    reason: str | None = Field(None, max_length=1000)  # the real reason to contact this person
    connection_note: str | None = Field(None, max_length=600)
    first_message: str | None = Field(None, max_length=3000)
    public_engagement: str | None = Field(None, max_length=1000)
    contribution: str | None = Field(None, max_length=1000)
    proposal: str | None = Field(None, max_length=1500)
    follow_up: str | None = Field(None, max_length=1000)


class PlanOut(Plan):
    actor: str | None = None
    updated_at: datetime | None = None
    note_problems: list[str] = []
    message_problems: list[str] = []


class ScorePart(BaseModel):
    key: str
    label: str
    points: int
    max: int
    why: str


class FounderOut(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID | None
    company_id: uuid.UUID | None
    connected: bool
    name: str
    headline: str | None
    company_name: str | None
    profile_url: str | None
    country: str | None
    city: str | None
    segment: str
    connected_on: date | None
    status: str
    status_reason: str | None
    role: str
    website: str | None
    industry: str | None
    industry_checked: bool  # False: a guess from the company's name
    venture_type: str | None
    company_stage: str | None
    business_model: str | None
    research_status: str
    researched_at: datetime | None
    stage: str
    off_limits_reason: str | None
    next_action: str | None
    next_action_on: date | None
    score: int
    opportunity_score: int
    relationship_score: int
    tier: int | None
    reached: bool  # you wrote to them, or they wrote to you
    reach: str
    reach_note: str
    summary: str | None  # what the company does, from research
    best_idea: str | None


class HistoryItem(BaseModel):
    at: datetime
    what: str
    who: str


class EngagementIn(_In):
    what: str = Field(min_length=3, max_length=300)
    details: str | None = Field(None, max_length=2000)
    on: date


class EngagementOut(BaseModel):
    id: uuid.UUID
    what: str
    details: str | None
    on: date | None


class OutreachRef(BaseModel):
    id: uuid.UUID
    purpose: str
    status: str
    last_contacted_at: datetime | None
    last_response_at: datetime | None


class FounderDetail(FounderOut):
    notes: str | None
    findings: list[FindingOut]
    ideas: list[IdeaOut]
    plan: PlanOut
    score_detail: list[ScorePart]
    missing_topics: list[str]
    engagements: list[EngagementOut]
    outreach: list[OutreachRef]
    history: list[HistoryItem]


class OptionOut(BaseModel):
    key: str
    label: str


class FounderOptions(BaseModel):
    statuses: list[OptionOut]
    roles: list[OptionOut]
    segments: list[OptionOut]
    research_statuses: list[OptionOut]
    pipeline: list[OptionOut]
    company_stages: list[OptionOut]
    venture_types: list[OptionOut]
    business_models: list[OptionOut]
    topics: list[OptionOut]
    source_types: list[OptionOut]
    idea_kinds: list[OptionOut]
    idea_statuses: list[OptionOut]
    strategies: list[OptionOut]
    tiers: list[OptionOut]
    countries: list[str]  # those your founders live in
    cities: list[str]
    industries: list[str]


class Summary(BaseModel):
    total: int
    confirmed: int
    claimed: int
    potential: int
    startups: int
    pakistan: int
    england: int
    connections: int
    discoveries: int
    not_reached: int
    companies_researched: int
    with_opportunity: int
    ideas_ready: int
    insufficient: int
    due: int
    by_stage: dict[str, int]
    by_segment: dict[str, int]
    by_tier: dict[str, int]
    ai_ready: bool
    web_ready: bool


class WeeklyItem(BaseModel):
    founder: FounderOut
    kind: Literal["reply", "due", "engage", "research"]
    why: str
    company: str | None
    opportunity: str | None
    contribution: str | None
    missing: list[str]
    strategy: str | None
    first_action: str
    effort_hours: float
    next_on: date


class Weekly(BaseModel):
    week_of: date
    hours: int
    planned_hours: float
    items: list[WeeklyItem]
    left_out: int  # good candidates that didn't fit the time


class SettingsIO(_In):
    offer: str | None = Field(None, max_length=2000)
    hours_per_week: int = Field(6, ge=1, le=60)
    avoid_companies: list[Annotated[str, Field(min_length=2, max_length=120)]] = Field(
        default_factory=list, max_length=100
    )


class SyncOut(BaseModel):
    added: int
    updated: int
    linked: int
    off_limits: int


class ResearchIn(_In):
    founder_ids: list[uuid.UUID] | None = Field(None, max_length=50)
    segment: Segment | None = None
    limit: int = Field(10, ge=1, le=50)
    mode: Literal["research", "ideas"] = "research"
    redo: bool = False


class ResearchEstimate(BaseModel):
    founders: int
    searches: int
    model_calls: int
    ai_ready: bool
    web_ready: bool


class DiscoverIn(_In):
    place: str = Field(min_length=2, max_length=80)  # a country or a city
    sector: str | None = Field(None, max_length=80)


class ActivityItem(HistoryItem):
    founder_id: uuid.UUID | None
    name: str | None


class DraftOut(BaseModel):
    outreach_id: uuid.UUID

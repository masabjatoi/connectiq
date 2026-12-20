import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.people.schemas import PersonOut

FieldName = Literal["position", "company", "email", "country", "city"]


class CountryOut(BaseModel):
    name: str
    code: str  # ISO 3166-1 alpha-2
    count: int = 0  # your people with this country


class CityOut(BaseModel):
    name: str  # the standard city name, as stored
    country: str | None
    count: int  # your people in this city


class FacetOut(BaseModel):
    key: str
    label: str
    count: int


class ContactFacets(BaseModel):
    """The values the people filters offer, from the same data the filters match against."""

    countries: list[CountryOut]  # every country, with how many of your people are there
    cities: list[CityOut]  # the cities your people are in, most people first
    industries: list[FacetOut]
    outreach_statuses: list[FacetOut]


class ContactRow(BaseModel):
    id: uuid.UUID
    profile_url: str | None
    first_name: str | None
    last_name: str | None
    full_name: str | None
    position: str | None
    company_name: str | None
    company_id: uuid.UUID | None
    email: str | None
    country: str | None
    city: str | None
    connected_on: date | None
    categories: list[str]
    seniority: str
    field_status: dict[str, str]
    in_latest_import: bool
    # From imported LinkedIn messages (Phase 7).
    messages_sent: int = 0
    messages_received: int = 0
    last_message_at: datetime | None = None


class CandidateOut(BaseModel):
    """One value proposed for a field, with where it came from."""

    fact_id: uuid.UUID | None  # None: the value in the person's newest import row
    value: str | None
    status: str
    source: str
    observed_at: datetime | None
    confidence: Decimal | None = None
    note: str | None = None
    evidence_url: str | None = None
    current: bool  # False: superseded (kept as history)
    winner: bool = False


class FieldOut(BaseModel):
    field: FieldName
    value: str | None
    state: str  # manually_verified | verified | unverified | inferred | unknown | conflicting
    source: str | None
    observed_at: datetime | None
    candidates: list[CandidateOut]
    conflicts: list[CandidateOut]


class ImportRowOut(BaseModel):
    """One original import row of this person: what that file said, unchanged."""

    connection_id: uuid.UUID
    job_id: uuid.UUID
    batch_id: uuid.UUID | None
    source_filename: str | None
    uploaded_at: datetime | None
    row_number: int
    position: str | None
    company: str | None
    email: str | None
    connected_on: date | None
    categories: list[str]
    seniority: str
    latest: bool


class CompanyRef(BaseModel):
    id: uuid.UUID
    name: str


class AuditOut(BaseModel):
    action: str
    actor: str
    changes: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class ContactDetail(BaseModel):
    id: uuid.UUID
    profile_key: str | None
    profile_url: str | None
    first_name: str | None
    last_name: str | None
    full_name: str | None
    connected_on: date | None
    categories: list[str]
    seniority: str
    company: CompanyRef | None
    fields: list[FieldOut]
    imports: list[ImportRowOut]
    first_seen: datetime | None
    in_latest_import: bool
    saved: PersonOut
    audit: list[AuditOut]
    created_at: datetime
    updated_at: datetime


class FactIn(BaseModel):
    """Your statement about a field. No value means "I checked, and it isn't known"."""

    field: FieldName
    value: str | None = Field(default=None, max_length=600)
    note: str | None = Field(default=None, max_length=2000)
    source_url: str | None = Field(default=None, max_length=2000)

    @field_validator("source_url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("The source must be a web address starting with http:// or https://.")
        return value


class CompanyRow(BaseModel):
    id: uuid.UUID
    name: str
    company_key: str
    contacts: int
    website: str | None
    hq_country: str | None
    industry: str | None
    field_status: dict[str, str] = {}
    researched_at: datetime | None = None


class CompanyDetail(CompanyRow):
    domain: str | None
    size_band: str | None
    description: str | None
    careers_url: str | None
    last_verified_at: datetime | None
    spellings: list[str]


class ImportBatchOut(BaseModel):
    id: uuid.UUID
    kind: str
    job_id: uuid.UUID | None
    source_filename: str | None
    uploaded_at: datetime | None
    status: str
    rows: int
    contacts_new: int
    contacts_existing: int
    rows_unlinked: int
    changes: dict[str, Any]
    applied_at: datetime
    removed_at: datetime | None

    model_config = {"from_attributes": True}

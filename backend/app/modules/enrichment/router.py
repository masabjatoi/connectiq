"""Enrichment: coverage, country detection, company research runs, and company facts you confirm or correct."""

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.contacts.models import Company, Evidence
from app.modules.contacts.service import standard_country
from app.modules.enrichment import company_facts, geo, profiles, research, service
from app.modules.enrichment.models import COMPANY_FIELDS, CompanyFact, EnrichmentRun

router = APIRouter(prefix="/api/v1", tags=["enrichment"])

CompanyField = Literal[COMPANY_FIELDS]  # type: ignore[valid-type]


class Options(BaseModel):
    industries: list[str]
    countries: list[str]
    size_bands: list[str]


class Coverage(BaseModel):
    contacts: int
    contacts_with_country: int
    country_by_status: dict[str, int]
    companies: int
    companies_researched: int
    companies_with_industry: int
    companies_with_hq_country: int
    people_with_company_industry: int
    people_with_company_hq: int
    industry_by_status: dict[str, int]
    ai_ready: bool
    web_ready: bool
    contacts_looked_up: int
    profiles_ready: bool


class DetectOut(BaseModel):
    people_found: int
    people_added: int
    people_removed: int
    companies_found: int
    companies_added: int
    by_country: dict[str, int]


class Estimate(BaseModel):
    companies: int
    people: int
    model_calls: int
    searches: int
    ai_ready: bool
    web_ready: bool


class RunIn(BaseModel):
    limit: int = Field(300, ge=1, le=service.MAX_COMPANIES)
    min_people: int = Field(2, ge=1, le=1000)
    use_web: bool = False
    redo: bool = False


class RunOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    use_web: bool
    total: int
    processed: int
    updated: int
    unknown: int
    model_calls: int
    searches: int
    error_code: str | None
    error_message: str | None
    summary: dict[str, Any]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def build(cls, r: EnrichmentRun) -> "RunOut":
        return cls(**{k: getattr(r, k) for k in cls.model_fields})


class StatusOut(BaseModel):
    coverage: Coverage
    latest_run: RunOut | None
    latest_profile_run: RunOut | None


class ProfileRunIn(BaseModel):
    objective: str | None = Field(None, max_length=60)
    contact_ids: list[uuid.UUID] | None = Field(None, max_length=profiles.MAX_PROFILES)
    everyone: bool = False  # newest connections first, when neither of the above is given
    limit: int = Field(25, ge=1, le=profiles.MAX_PROFILES)
    redo: bool = False


class ProfileEstimate(BaseModel):
    profiles: int
    cost: float | None
    ready: bool


@router.get("/enrichment/options", response_model=Options)
def options(_: User = Depends(current_user)) -> Options:
    return Options(
        industries=list(research.INDUSTRIES), countries=list(geo.KNOWN), size_bands=list(research.SIZE_BANDS)
    )


@router.get("/enrichment/status", response_model=StatusOut)
def enrichment_status(user: User = Depends(current_user), db: Session = Depends(get_session)) -> StatusOut:
    run = service.latest_run(db, user.id)
    lookup = service.latest_run(db, user.id, profiles.KIND)
    return StatusOut(
        coverage=Coverage(**service.coverage(db, user.id), **profiles.coverage(db, user.id)),
        latest_run=RunOut.build(run) if run else None,
        latest_profile_run=RunOut.build(lookup) if lookup else None,
    )


@router.get("/enrichment/profiles/estimate", response_model=ProfileEstimate)
def profile_estimate(
    objective: str | None = Query(None, max_length=60),
    contact_id: uuid.UUID | None = None,
    everyone: bool = False,
    limit: int = Query(25, ge=1, le=profiles.MAX_PROFILES),
    redo: bool = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ProfileEstimate:
    return ProfileEstimate(
        **profiles.estimate(
            db,
            user.id,
            objective_key=objective,
            contact_ids=[contact_id] if contact_id else None,
            limit=limit,
            redo=redo,
            everyone=everyone,
        )
    )


@router.post("/enrichment/profile-runs", response_model=RunOut, status_code=status.HTTP_201_CREATED)
def start_profile_run(
    body: ProfileRunIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> RunOut:
    """Look up where people are from their public LinkedIn profiles. Only profile URLs are sent to Bright Data."""
    run = profiles.start(
        db,
        user.id,
        objective_key=body.objective,
        contact_ids=body.contact_ids,
        limit=body.limit,
        redo=body.redo,
        everyone=body.everyone,
    )
    return RunOut.build(run)


@router.post("/enrichment/detect-countries", response_model=DetectOut)
def detect_countries(user: User = Depends(current_user), db: Session = Depends(get_session)) -> DetectOut:
    """Find headquarters countries named in company names, and retire old guesses of people's countries. Free."""
    r = service.detect_countries(db, user.id)
    return DetectOut(**r.__dict__)


@router.get("/enrichment/estimate", response_model=Estimate)
def estimate(
    limit: int = Query(300, ge=1, le=service.MAX_COMPANIES),
    min_people: int = Query(2, ge=1, le=1000),
    use_web: bool = False,
    redo: bool = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Estimate:
    return Estimate(**service.estimate(db, user.id, limit, min_people, use_web, redo))


@router.post("/enrichment/runs", response_model=RunOut, status_code=status.HTTP_201_CREATED)
def start_run(body: RunIn, user: User = Depends(current_user), db: Session = Depends(get_session)) -> RunOut:
    """Research companies in the background. Only company names are sent to the AI provider."""
    run = service.start(
        db, user.id, limit=body.limit, min_people=body.min_people, use_web=body.use_web, redo=body.redo
    )
    return RunOut.build(run)


@router.get("/enrichment/runs/{run_id}", response_model=RunOut)
def get_run(
    run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> RunOut:
    return RunOut.build(service.get_run(db, user.id, run_id))


@router.post("/enrichment/runs/{run_id}/stop", response_model=RunOut)
def stop_run(
    run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> RunOut:
    return RunOut.build(service.stop(db, user.id, run_id))


# --- Company facts -----------------------------------------------------------------------------------------------


class CompanyFactOut(BaseModel):
    id: uuid.UUID
    field: str
    value: str | None
    status: str
    source: str
    confidence: float | None
    note: str | None
    evidence_url: str | None
    evidence_excerpt: str | None
    actor: str
    observed_at: datetime
    current: bool


class CompanyFactsOut(BaseModel):
    company_id: uuid.UUID
    values: dict[str, str | None]
    field_status: dict[str, str]
    researched_at: datetime | None
    facts: list[CompanyFactOut]


class CompanyFactIn(BaseModel):
    """Your value for a company field. No value means "I checked, and it isn't known"."""

    field: CompanyField
    value: str | None = Field(default=None, max_length=600)
    note: str | None = Field(default=None, max_length=2000)
    source_url: str | None = Field(default=None, max_length=2000)

    @field_validator("source_url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("Links must start with https:// or http://")
        return value


def _company(db: Session, owner_id: uuid.UUID, company_id: uuid.UUID) -> Company:
    c = db.get(Company, company_id)
    if c is None or c.owner_id != owner_id:
        raise not_found()
    return c


def _facts_out(db: Session, c: Company) -> CompanyFactsOut:
    rows = db.execute(
        select(CompanyFact, Evidence)
        .outerjoin(Evidence, Evidence.id == CompanyFact.evidence_id)
        .where(CompanyFact.company_id == c.id, CompanyFact.owner_id == c.owner_id)
        .order_by(CompanyFact.observed_at.desc())
        .limit(200)
    ).all()
    return CompanyFactsOut(
        company_id=c.id,
        values={f: getattr(c, f) for f in COMPANY_FIELDS},
        field_status=c.field_status or {},
        researched_at=c.researched_at,
        facts=[
            CompanyFactOut(
                id=f.id,
                field=f.field,
                value=f.value,
                status=f.status,
                source=f.source,
                confidence=float(f.confidence) if f.confidence is not None else None,
                note=f.note,
                evidence_url=e.url if e else None,
                evidence_excerpt=e.excerpt if e else None,
                actor=f.actor,
                observed_at=f.observed_at,
                current=f.superseded_at is None,
            )
            for f, e in rows
        ],
    )


@router.get("/companies/{company_id}/facts", response_model=CompanyFactsOut)
def company_facts_list(
    company_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> CompanyFactsOut:
    return _facts_out(db, _company(db, user.id, company_id))


@router.post(
    "/companies/{company_id}/facts", response_model=CompanyFactsOut, status_code=status.HTTP_201_CREATED
)
def add_company_fact(
    company_id: uuid.UUID,
    body: CompanyFactIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> CompanyFactsOut:
    """Confirm or correct a company value. Yours wins over imports, research and AI."""
    c = _company(db, user.id, company_id)
    value = (body.value or "").strip() or None
    if value and body.field == "hq_country":
        value = standard_country(value)
    company_facts.add(
        db,
        user.id,
        [
            company_facts.NewCompanyFact(
                company_id=c.id,
                field=body.field,
                value=value,
                status="manually_verified" if value else "unknown",
                source="manual",
                note=body.note,
                evidence_url=body.source_url,
            )
        ],
    )
    db.refresh(c)
    return _facts_out(db, c)


@router.delete("/companies/{company_id}/facts/{field}", response_model=CompanyFactsOut)
def withdraw_company_fact(
    company_id: uuid.UUID,
    field: CompanyField,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> CompanyFactsOut:
    """Withdraw your value for a field; the next strongest value shows again."""
    c = _company(db, user.id, company_id)
    company_facts.withdraw(db, user.id, c.id, field, actor="user")
    db.refresh(c)
    return _facts_out(db, c)

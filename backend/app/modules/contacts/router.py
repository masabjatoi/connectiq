"""Canonical contacts, companies and import history (Phase 6)."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core import countries
from app.core.pagination import Page, PageParams, Sort, page_params, sort_params
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.contacts import service
from app.modules.contacts.schemas import (
    CompanyDetail,
    CompanyRow,
    ContactDetail,
    ContactFacets,
    ContactRow,
    CountryOut,
    FactIn,
    FieldName,
    ImportBatchOut,
)
from app.modules.enrichment import geo
from app.modules.events.service import emit

router = APIRouter(prefix="/api/v1", tags=["contacts"])

OutreachState = Literal[
    "none",
    "not_contacted",
    "researching",
    "draft_ready",
    "awaiting_approval",
    "contacted",
    "awaiting_response",
    "replied",
    "interested",
    "not_interested",
    "follow_up_due",
    "meeting_scheduled",
    "opportunity_identified",
    "closed",
    "do_not_contact",
]
FieldState = Literal["manually_verified", "verified", "unverified", "inferred", "unknown", "conflicting"]


@router.get("/contacts", response_model=Page[ContactRow])
def list_contacts(
    q: str | None = Query(None, max_length=100),
    categories: list[str] = Query([], max_length=20),
    seniority: list[str] = Query([], max_length=10),
    company_id: uuid.UUID | None = Query(None),
    country: list[str] = Query([], max_length=50),
    city: list[str] = Query([], max_length=50, description="Exact standard city names, e.g. Lahore"),
    has_email: bool | None = Query(None),
    missing: list[FieldName] = Query([], max_length=5),
    field: FieldName | None = Query(None),
    state: FieldState | None = Query(None),
    in_latest_import: bool | None = Query(None),
    has_messages: bool | None = Query(None),
    replied: bool | None = Query(None),
    industry: list[str] = Query([], max_length=30),
    outreach: list[OutreachState] = Query([], max_length=15),
    connected_from: date | None = Query(None),
    connected_to: date | None = Query(None),
    params: PageParams = Depends(page_params()),
    sort: Sort = Depends(sort_params(*service.CONTACT_SORTS)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[ContactRow]:
    """One row per person, whatever the number of imports they appear in."""
    filters = service.ContactFilters(
        q=(q or "").strip() or None,
        categories=tuple(categories),
        seniority=tuple(seniority),
        company_id=company_id,
        country=service.country_names(country),
        city=tuple(dict.fromkeys(c for c in (geo.standard_city(v) for v in city) if c)),
        has_email=has_email,
        missing=tuple(missing),
        field=field,
        state=state,
        in_latest_import=in_latest_import,
        has_messages=has_messages,
        replied=replied,
        industries=tuple(i.strip() for i in industry if i.strip()),
        outreach=tuple(outreach),
        connected_from=connected_from,
        connected_to=connected_to,
    )
    items, total = service.list_contacts(db, user.id, filters, params, sort)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.get("/contacts/facets", response_model=ContactFacets)
def contact_facets(user: User = Depends(current_user), db: Session = Depends(get_session)) -> ContactFacets:
    """What the people filters can offer, with counts: every country, your industries, outreach statuses."""
    return service.facets(db, user.id)


@router.get("/countries", response_model=list[CountryOut])
def list_countries(user: User = Depends(current_user)) -> list[CountryOut]:
    """Every country (ISO 3166-1), by its standard name. The names ConnectIQ stores and filters on."""
    return [CountryOut(name=c.name, code=c.code) for c in countries.all_countries()]


@router.get("/contacts/{contact_id}", response_model=ContactDetail)
def contact_detail(
    contact_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ContactDetail:
    return service.contact_detail(db, user.id, contact_id)


@router.post(
    "/contacts/{contact_id}/facts", response_model=ContactDetail, status_code=status.HTTP_201_CREATED
)
def add_fact(
    contact_id: uuid.UUID,
    body: FactIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ContactDetail:
    """Record your value for a field (or "not known"). It outranks imported and inferred values from now on;
    a newer import that disagrees is shown as a conflict for you to decide, never applied silently."""
    service.add_fact(db, user.id, contact_id, body)
    emit(db, user.id, "contact.updated", {"contact_id": str(contact_id)})
    return service.contact_detail(db, user.id, contact_id)


@router.delete("/contacts/{contact_id}/fields/{field}", status_code=status.HTTP_204_NO_CONTENT)
def undo_field(
    contact_id: uuid.UUID,
    field: FieldName,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    """Withdraw your values for a field. It falls back to the next strongest source."""
    service.undo_field(db, user.id, contact_id, field)
    emit(db, user.id, "contact.updated", {"contact_id": str(contact_id)})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/companies", response_model=Page[CompanyRow])
def list_companies(
    q: str | None = Query(None, max_length=100),
    params: PageParams = Depends(page_params()),
    sort: Sort = Depends(sort_params(*service.COMPANY_SORTS)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[CompanyRow]:
    items, total = service.list_companies(db, user.id, (q or "").strip() or None, params, sort)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.get("/companies/{company_id}", response_model=CompanyDetail)
def company_detail(
    company_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> CompanyDetail:
    return service.company_detail(db, user.id, company_id)


@router.get("/import-batches", response_model=list[ImportBatchOut])
def import_batches(
    user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[ImportBatchOut]:
    return service.list_batches(db, user.id)

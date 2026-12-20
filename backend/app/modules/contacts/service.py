"""Reading and editing canonical contacts and companies. Always for one owner."""

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any, cast

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core import countries
from app.core.errors import UnprocessableError, not_found
from app.core.pagination import PageParams, Sort
from app.modules.audit import service as audit
from app.modules.connections.filters import escape_like
from app.modules.connections.models import Connection
from app.modules.contacts import facts, resolve
from app.modules.contacts.models import FIELDS, Company, Contact, ContactFact, Evidence, ImportBatch
from app.modules.contacts.schemas import (
    AuditOut,
    CandidateOut,
    CityOut,
    CompanyDetail,
    CompanyRef,
    CompanyRow,
    ContactDetail,
    ContactFacets,
    ContactRow,
    CountryOut,
    FacetOut,
    FactIn,
    FieldOut,
    ImportBatchOut,
    ImportRowOut,
)
from app.modules.enrichment import geo
from app.modules.jobs.models import ProcessingJob
from app.modules.outreach.models import STATUSES as OUTREACH_STATUSES
from app.modules.outreach.models import Outreach
from app.modules.people import service as people

CONTACT_SORTS: dict[str, Any] = {
    "name": func.lower(Contact.full_name),
    "company": func.lower(Contact.company_name),
    "position": func.lower(Contact.position),
    "country": func.lower(Contact.country),
    "city": func.lower(Contact.city),
    "connected_on": Contact.connected_on,
    "updated": Contact.updated_at,
    "last_message": Contact.last_message_at,
    "messages": Contact.messages_sent + Contact.messages_received,
}
COMPANY_SORTS = ("name", "contacts")


@dataclass(frozen=True)
class ContactFilters:
    q: str | None = None
    categories: tuple[str, ...] = ()
    seniority: tuple[str, ...] = ()
    company_id: uuid.UUID | None = None
    company_name: str | None = None  # the company name contains these words
    country: tuple[str, ...] = ()
    city: tuple[str, ...] = ()  # exact standard city names
    has_email: bool | None = None
    missing: tuple[str, ...] = ()  # fields with no value
    field: str | None = None  # with state: contacts whose field is in that state
    state: str | None = None
    in_latest_import: bool | None = None
    has_messages: bool | None = None  # any imported conversation with them
    replied: bool | None = None  # they sent at least one message
    industries: tuple[str, ...] = ()  # their company's industry
    outreach: tuple[str, ...] = ()  # an outreach thread in one of these statuses; "none" = never in outreach
    connected_from: date | None = None
    connected_to: date | None = None


def country_names(values: list[str]) -> tuple[str, ...]:
    """Filter values as stored country names. A value that isn't a country is refused, never widened to text."""
    names = []
    for v in values:
        if not v.strip():
            continue
        named = countries.normalize(v)
        if named is None:
            raise UnprocessableError("country.unknown", f"'{v[:60]}' isn't a country.")
        names.append(named)
    return tuple(dict.fromkeys(names))


def latest_batch_id(db: Session, owner_id: uuid.UUID) -> uuid.UUID | None:
    """The newest applied connections import (by upload order)."""
    return db.scalar(
        select(ImportBatch.id)
        .where(
            ImportBatch.owner_id == owner_id,
            ImportBatch.kind == "connections",
            ImportBatch.status == "applied",
        )
        .order_by(ImportBatch.uploaded_at.desc().nulls_last(), ImportBatch.applied_at.desc())
        .limit(1)
    )


def _contacts_query(db: Session, owner_id: uuid.UUID, f: ContactFilters) -> Select[Any]:
    stmt = cast(
        Select[Any],
        select(Contact, Connection.categories, Connection.seniority)
        .outerjoin(Connection, Connection.id == Contact.latest_connection_id)
        .where(Contact.owner_id == owner_id),
    )
    if f.q:
        stmt = stmt.where(Contact.search_text.like(f"%{escape_like(f.q.lower())}%", escape="\\"))
    if f.categories:
        stmt = stmt.where(Connection.categories.overlap(list(f.categories)))
    if f.seniority:
        stmt = stmt.where(Connection.seniority.in_(f.seniority))
    if f.company_id:
        stmt = stmt.where(Contact.company_id == f.company_id)
    if f.company_name:
        stmt = stmt.where(
            func.lower(Contact.company_name).like(f"%{escape_like(f.company_name.lower())}%", escape="\\")
        )
    if f.country:  # exact: the person's resolved country, never a word in their title or company
        stmt = stmt.where(Contact.country.in_(f.country))
    if f.city:
        stmt = stmt.where(Contact.city.in_(f.city))
    if f.industries:
        in_industry = select(Company.id).where(
            Company.owner_id == owner_id, func.lower(Company.industry).in_([i.lower() for i in f.industries])
        )
        stmt = stmt.where(Contact.company_id.in_(in_industry))
    if f.outreach:
        statuses = [s for s in f.outreach if s != "none"]
        conditions: list[Any] = []
        if statuses:
            conditions.append(
                exists().where(Outreach.contact_id == Contact.id, Outreach.status.in_(statuses))
            )
        if "none" in f.outreach:
            conditions.append(~exists().where(Outreach.contact_id == Contact.id))
        stmt = stmt.where(or_(*conditions))
    if f.connected_from:
        stmt = stmt.where(Contact.connected_on >= f.connected_from)
    if f.connected_to:
        stmt = stmt.where(Contact.connected_on <= f.connected_to)
    if f.has_email is not None:
        stmt = stmt.where(Contact.email.is_not(None) if f.has_email else Contact.email.is_(None))
    columns = {"position": Contact.position, "company": Contact.company_name, "email": Contact.email}
    columns |= {"country": Contact.country, "city": Contact.city}
    for name in f.missing:
        stmt = stmt.where(columns[name].is_(None))
    if f.field and f.state:
        stmt = stmt.where(Contact.field_status[f.field].astext == f.state)
    if f.in_latest_import is not None:
        latest = latest_batch_id(db, owner_id)
        seen = Contact.last_seen_batch_id == latest if latest else Contact.id.is_(None)
        stmt = stmt.where(seen if f.in_latest_import else or_(~seen, Contact.last_seen_batch_id.is_(None)))
    if f.has_messages is not None:
        stmt = stmt.where(
            Contact.last_message_at.is_not(None) if f.has_messages else Contact.last_message_at.is_(None)
        )
    if f.replied is not None:
        stmt = stmt.where(Contact.messages_received > 0 if f.replied else Contact.messages_received == 0)
    return stmt


def list_contacts(
    db: Session, owner_id: uuid.UUID, f: ContactFilters, params: PageParams, sort: Sort
) -> tuple[list[ContactRow], int]:
    stmt = _contacts_query(db, owner_id, f)
    order = sort.clauses(CONTACT_SORTS, [func.lower(Contact.full_name).asc().nulls_last()], Contact.id)
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = db.execute(stmt.order_by(*order).limit(params.page_size).offset(params.offset)).all()
    latest = latest_batch_id(db, owner_id)
    return [_row(c, cats, level, latest) for c, cats, level in rows], total


def facets(db: Session, owner_id: uuid.UUID) -> ContactFacets:
    by_country = dict(
        db.execute(
            select(Contact.country, func.count())
            .where(Contact.owner_id == owner_id, Contact.country.is_not(None))
            .group_by(Contact.country)
        ).all()
    )
    cities = db.execute(
        select(Contact.city, Contact.country, func.count())
        .where(Contact.owner_id == owner_id, Contact.city.is_not(None))
        .group_by(Contact.city, Contact.country)
        .order_by(func.count().desc(), Contact.city)
    ).all()
    industries = db.execute(
        select(Company.industry, func.count(Contact.id))
        .join(Contact, Contact.company_id == Company.id)
        .where(Company.owner_id == owner_id, Company.industry.is_not(None))
        .group_by(Company.industry)
        .order_by(func.count(Contact.id).desc(), Company.industry)
    ).all()
    latest = db.execute(
        select(Outreach.status, func.count(func.distinct(Outreach.contact_id)))
        .where(Outreach.owner_id == owner_id)
        .group_by(Outreach.status)
    ).all()
    in_outreach = dict(latest)
    reached = (
        db.scalar(select(func.count(func.distinct(Outreach.contact_id))).where(Outreach.owner_id == owner_id))
        or 0
    )
    total = db.scalar(select(func.count()).select_from(Contact).where(Contact.owner_id == owner_id)) or 0
    return ContactFacets(
        countries=[
            CountryOut(name=c.name, code=c.code, count=by_country.get(c.name, 0))
            for c in countries.all_countries()
        ],
        cities=[CityOut(name=c, country=k, count=n) for c, k, n in cities],
        industries=[FacetOut(key=i, label=i, count=n) for i, n in industries],
        outreach_statuses=[FacetOut(key="none", label="Never contacted", count=int(total) - int(reached))]
        + [FacetOut(key=k, label=label, count=in_outreach.get(k, 0)) for k, label in OUTREACH_STATUSES],
    )


def _row(
    c: Contact, categories: list[str] | None, seniority: str | None, latest: uuid.UUID | None
) -> ContactRow:
    return ContactRow(
        id=c.id,
        profile_url=c.profile_url,
        first_name=c.first_name,
        last_name=c.last_name,
        full_name=c.full_name,
        position=c.position,
        company_name=c.company_name,
        company_id=c.company_id,
        email=c.email,
        country=c.country,
        city=c.city,
        connected_on=c.connected_on,
        categories=list(categories or []),
        seniority=seniority or "unknown",
        field_status=dict(c.field_status or {}),
        in_latest_import=latest is not None and c.last_seen_batch_id == latest,
        messages_sent=c.messages_sent,
        messages_received=c.messages_received,
        last_message_at=c.last_message_at,
    )


def get_contact(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID) -> Contact:
    contact = db.scalars(
        select(Contact).where(Contact.owner_id == owner_id, Contact.id == contact_id)
    ).first()
    if contact is None:
        raise not_found()
    return contact


def _candidate(
    c: resolve.Candidate, *, current: bool, winner: bool, evidence: dict[uuid.UUID, str | None]
) -> CandidateOut:
    return CandidateOut(
        fact_id=c.fact_id,
        value=c.value,
        status=c.status,
        source=c.source,
        observed_at=c.observed_at if c.source != "import" or c.observed_at.year > 1970 else None,
        confidence=c.confidence,
        note=c.note,
        evidence_url=evidence.get(c.fact_id) if c.fact_id else None,
        current=current,
        winner=winner,
    )


def contact_detail(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID) -> ContactDetail:
    contact = get_contact(db, owner_id, contact_id)
    imports = db.execute(
        select(Connection, ImportBatch.id, ImportBatch.source_filename, ImportBatch.uploaded_at)
        .join(ProcessingJob, ProcessingJob.id == Connection.job_id)
        .outerjoin(ImportBatch, ImportBatch.job_id == Connection.job_id)
        .where(Connection.owner_id == owner_id, Connection.contact_id == contact.id)
        .order_by(ImportBatch.uploaded_at.desc().nulls_last(), Connection.id.desc())
    ).all()
    latest_row = next((r for r, *_ in imports if r.id == contact.latest_connection_id), None)
    observed = resolve.latest_rows(db, [latest_row.id]).get(latest_row.id) if latest_row else None
    imported = resolve.import_candidates(latest_row, observed[1]) if latest_row and observed else {}

    all_facts = list(
        db.scalars(
            select(ContactFact)
            .where(ContactFact.owner_id == owner_id, ContactFact.contact_id == contact.id)
            .order_by(ContactFact.observed_at.desc(), ContactFact.id.desc())
        )
    )
    evidence_ids = [f.evidence_id for f in all_facts if f.evidence_id]
    urls = (
        dict(db.execute(select(Evidence.id, Evidence.url).where(Evidence.id.in_(evidence_ids))).all())
        if evidence_ids
        else {}
    )
    evidence = {f.id: urls.get(f.evidence_id) for f in all_facts if f.evidence_id}
    current = [f for f in all_facts if f.superseded_at is None]
    resolved = resolve.resolve_all(current, imported)

    fields: list[FieldOut] = []
    for name in FIELDS:
        r = resolved[name]
        cands: list[CandidateOut] = []
        if name in imported:
            c = imported[name]
            cands.append(_candidate(c, current=True, winner=r.winner is c, evidence=evidence))
        for f in all_facts:
            if f.field != name:
                continue
            c = resolve.fact_candidate(f)
            is_winner = r.winner is not None and r.winner.fact_id == f.id
            cands.append(_candidate(c, current=f.superseded_at is None, winner=is_winner, evidence=evidence))
        fields.append(
            FieldOut(
                field=name,
                value=geo.standard_city(r.value) if name == "city" else r.value,  # as the list shows it
                state=r.state,
                source=r.winner.source if r.winner else None,
                observed_at=(
                    r.winner.observed_at
                    if r.winner and (r.winner.source != "import" or r.winner.observed_at.year > 1970)
                    else None
                ),
                candidates=cands,
                conflicts=[_candidate(c, current=True, winner=False, evidence=evidence) for c in r.rivals],
            )
        )

    company = db.get(Company, contact.company_id) if contact.company_id else None
    first_seen = db.scalar(
        select(ImportBatch.applied_at).where(ImportBatch.id == contact.first_seen_batch_id)
    )
    latest = latest_batch_id(db, owner_id)
    return ContactDetail(
        id=contact.id,
        profile_key=contact.profile_key,
        profile_url=contact.profile_url,
        first_name=contact.first_name,
        last_name=contact.last_name,
        full_name=contact.full_name,
        connected_on=contact.connected_on,
        categories=list(latest_row.categories) if latest_row else [],
        seniority=latest_row.seniority if latest_row else "unknown",
        company=CompanyRef(id=company.id, name=company.name) if company else None,
        fields=fields,
        imports=[
            ImportRowOut(
                connection_id=row.id,
                job_id=row.job_id,
                batch_id=batch_id,
                source_filename=filename,
                uploaded_at=uploaded_at,
                row_number=row.row_number,
                position=row.position,
                company=row.company,
                email=row.email,
                connected_on=row.connected_on,
                categories=list(row.categories),
                seniority=row.seniority,
                latest=row.id == contact.latest_connection_id,
            )
            for row, batch_id, filename, uploaded_at in imports
        ],
        first_seen=first_seen,
        in_latest_import=latest is not None and contact.last_seen_batch_id == latest,
        saved=people.person_out(db, owner_id, contact.profile_key),
        audit=[AuditOut.model_validate(a) for a in audit.for_entity(db, owner_id, "contact", contact.id)],
        created_at=contact.created_at,
        updated_at=contact.updated_at,
    )


def standard_country(value: str) -> str:
    """The standard name for a country you typed ("PK" -> "Pakistan"); anything else is refused, never stored."""
    named = countries.normalize(value)
    if named is None:
        raise UnprocessableError(
            "country.unknown", f"'{value[:60]}' isn't a country. Pick one from the list."
        )
    return named


def add_fact(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID, body: FactIn) -> None:
    contact = get_contact(db, owner_id, contact_id)
    value = (body.value or "").strip() or None
    if value and body.field == "country":
        value = standard_country(value)
    facts.add(
        db,
        owner_id,
        [
            facts.NewFact(
                contact_id=contact.id,
                field=body.field,
                value=value,
                status="manually_verified" if value else "unknown",
                source="manual",
                note=body.note,
                evidence_url=body.source_url,
            )
        ],
    )


def undo_field(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID, field: str) -> None:
    contact = get_contact(db, owner_id, contact_id)
    facts.undo_manual(db, owner_id, contact.id, field)


def list_companies(
    db: Session, owner_id: uuid.UUID, q: str | None, params: PageParams, sort: Sort
) -> tuple[list[CompanyRow], int]:
    counts = (
        select(Contact.company_id, func.count().label("n"))
        .where(Contact.owner_id == owner_id, Contact.company_id.is_not(None))
        .group_by(Contact.company_id)
        .subquery()
    )
    n = func.coalesce(counts.c.n, 0)
    stmt = (
        select(Company, n.label("contacts"))
        .outerjoin(counts, counts.c.company_id == Company.id)
        .where(Company.owner_id == owner_id)
    )
    if q:
        stmt = stmt.where(
            or_(
                Company.company_key.like(f"%{escape_like(q.lower())}%", escape="\\"),
                func.lower(Company.name).like(f"%{escape_like(q.lower())}%", escape="\\"),
            )
        )
    order = sort.clauses(
        {"name": func.lower(Company.name), "contacts": n}, [n.desc(), func.lower(Company.name)], Company.id
    )
    total = int(db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    rows = db.execute(stmt.order_by(*order).limit(params.page_size).offset(params.offset)).all()
    return [_company_row(c, int(count)) for c, count in rows], total


def _company_row(c: Company, count: int) -> CompanyRow:
    return CompanyRow(
        id=c.id,
        name=c.name,
        company_key=c.company_key,
        contacts=count,
        website=c.website,
        hq_country=c.hq_country,
        industry=c.industry,
        field_status=c.field_status or {},
        researched_at=c.researched_at,
    )


def company_detail(db: Session, owner_id: uuid.UUID, company_id: uuid.UUID) -> CompanyDetail:
    company = db.scalars(
        select(Company).where(Company.owner_id == owner_id, Company.id == company_id)
    ).first()
    if company is None:
        raise not_found()
    count = int(
        db.scalar(select(func.count()).where(Contact.owner_id == owner_id, Contact.company_id == company.id))
        or 0
    )
    spellings = list(
        db.scalars(
            select(Connection.company)
            .where(
                and_(Connection.owner_id == owner_id, Connection.company_key == company.company_key),
                Connection.company.is_not(None),
            )
            .group_by(Connection.company)
            .order_by(func.count().desc(), Connection.company)
            .limit(20)
        )
    )
    row = _company_row(company, count)
    return CompanyDetail(
        **row.model_dump(),
        domain=company.domain,
        size_band=company.size_band,
        description=company.description,
        careers_url=company.careers_url,
        last_verified_at=company.last_verified_at,
        spellings=[s for s in spellings if s],
    )


def list_batches(db: Session, owner_id: uuid.UUID) -> list[ImportBatchOut]:
    rows = db.scalars(
        select(ImportBatch)
        .where(ImportBatch.owner_id == owner_id)
        .order_by(ImportBatch.uploaded_at.desc().nulls_last(), ImportBatch.applied_at.desc())
        .limit(200)
    )
    return [ImportBatchOut.model_validate(b) for b in rows]

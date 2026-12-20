"""Dashboard numbers. Every number is a count over the owner's own records; nothing is estimated or hardcoded."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel
from sqlalchemy import distinct, func, select, text
from sqlalchemy.orm import Session

from app.modules.contacts.models import FIELD_STATES, FIELDS, Company, Contact, ContactFact, ImportBatch
from app.modules.contacts.service import latest_batch_id
from app.modules.people.models import ContactEvent, Person

_CLOSED = ("not_interested", "do_not_contact")


class LatestImport(BaseModel):
    id: uuid.UUID
    source_filename: str | None
    uploaded_at: datetime | None
    applied_at: datetime
    rows: int
    contacts_new: int
    contacts_existing: int
    rows_unlinked: int


class Network(BaseModel):
    contacts: int
    in_latest_import: int
    new_in_latest_import: int
    not_in_latest_import: int
    companies: int
    with_email: int
    with_country: int
    with_your_details: int  # at least one value you entered or confirmed
    with_conflicts: int


class Outreach(BaseModel):
    """From the saved details and contact history you logged (Phase 5)."""

    people_with_saved_details: int
    contacts_logged: int  # entries in contact history
    people_contacted: int
    people_replied: int
    follow_ups_due: int


class DashboardOut(BaseModel):
    network: Network
    field_states: dict[str, dict[str, int]]  # field -> state -> contacts
    outreach: Outreach
    latest_import: LatestImport | None
    imports: int


def _count(db: Session, stmt: object) -> int:
    return int(db.scalar(stmt) or 0)  # type: ignore[call-overload]


def dashboard(db: Session, owner_id: uuid.UUID, today: date) -> DashboardOut:
    mine = Contact.owner_id == owner_id
    latest = latest_batch_id(db, owner_id)
    in_latest = (
        _count(db, select(func.count()).where(mine, Contact.last_seen_batch_id == latest)) if latest else 0
    )
    new_latest = (
        _count(db, select(func.count()).where(mine, Contact.first_seen_batch_id == latest)) if latest else 0
    )
    total = _count(db, select(func.count()).where(mine))

    states: dict[str, dict[str, int]] = {name: dict.fromkeys(FIELD_STATES, 0) for name in FIELDS}
    for name in FIELDS:
        for state, n in db.execute(
            select(Contact.field_status[name].astext, func.count()).where(mine).group_by(text("1"))
        ).all():
            states[name][state or "unknown"] = states[name].get(state or "unknown", 0) + int(n)
    conflicts = _count(
        db,
        select(func.count()).where(
            mine, func.jsonb_path_exists(Contact.field_status, text("'$.* ? (@ == \"conflicting\")'"))
        ),
    )
    yours = _count(
        db,
        select(func.count(distinct(ContactFact.contact_id))).where(
            ContactFact.owner_id == owner_id,
            ContactFact.source == "manual",
            ContactFact.superseded_at.is_(None),
        ),
    )
    network = Network(
        contacts=total,
        in_latest_import=in_latest,
        new_in_latest_import=new_latest,
        not_in_latest_import=total - in_latest if latest else 0,
        companies=_count(db, select(func.count()).where(Company.owner_id == owner_id)),
        with_email=_count(db, select(func.count()).where(mine, Contact.email.is_not(None))),
        with_country=_count(db, select(func.count()).where(mine, Contact.country.is_not(None))),
        with_your_details=yours,
        with_conflicts=conflicts,
    )

    events = ContactEvent.owner_id == owner_id
    outreach = Outreach(
        people_with_saved_details=_count(db, select(func.count()).where(Person.owner_id == owner_id)),
        contacts_logged=_count(db, select(func.count()).where(events)),
        people_contacted=_count(
            db,
            select(func.count(distinct(ContactEvent.contact_id))).where(
                events, ContactEvent.direction == "outbound"
            ),
        ),
        people_replied=_count(
            db,
            select(func.count(distinct(ContactEvent.contact_id))).where(
                events, ContactEvent.direction == "inbound"
            ),
        ),
        follow_ups_due=_count(
            db,
            select(func.count()).where(
                Person.owner_id == owner_id, Person.next_follow_up <= today, Person.status.not_in(_CLOSED)
            ),
        ),
    )

    batch = db.get(ImportBatch, latest) if latest else None
    return DashboardOut(
        network=network,
        field_states=states,
        outreach=outreach,
        latest_import=(
            LatestImport(
                id=batch.id,
                source_filename=batch.source_filename,
                uploaded_at=batch.uploaded_at,
                applied_at=batch.applied_at,
                rows=batch.rows,
                contacts_new=batch.contacts_new,
                contacts_existing=batch.contacts_existing,
                rows_unlinked=batch.rows_unlinked,
            )
            if batch
            else None
        ),
        imports=_count(
            db,
            select(func.count()).where(ImportBatch.owner_id == owner_id, ImportBatch.status == "applied"),
        ),
    )

"""Saved records and contact history, always for one owner and one profile key."""

import uuid
from collections.abc import Iterable
from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError, not_found
from app.modules.connections.models import Connection
from app.modules.connections.schemas import ConnectionOut
from app.modules.contacts import facts, sync
from app.modules.contacts.facts import NewFact
from app.modules.people.models import (
    CHANNELS,
    DEFAULT_STATUS,
    STATUS_LABELS,
    STATUSES,
    ContactEvent,
    Person,
)
from app.modules.people.schemas import (
    ContactEventIn,
    ContactEventOut,
    OptionOut,
    PeopleOptionsOut,
    PeopleSummaryOut,
    PersonIn,
    PersonOut,
    PersonSummary,
    StatusCount,
    ValueCount,
)

MAX_EVENTS = 500  # per person
_KEY_CHUNK = 5000
# A contact moves these statuses forward; any other status is the user's choice and is kept.
_AFTER_OUTBOUND = {"not_contacted": "contacted", "to_contact": "contacted"}
_AFTER_INBOUND = {"not_contacted": "replied", "to_contact": "replied", "contacted": "replied"}


def require_key(connection: Connection) -> str:
    if not connection.profile_key:
        raise UnprocessableError(
            "people.no_profile_url",
            "This row has no LinkedIn profile URL, so details can't be saved for it.",
        )
    return connection.profile_key


def find(db: Session, owner_id: uuid.UUID, key: str) -> Person | None:
    return db.scalars(select(Person).where(Person.owner_id == owner_id, Person.profile_key == key)).first()


def _events(db: Session, owner_id: uuid.UUID, key: str) -> list[ContactEvent]:
    return list(
        db.scalars(
            select(ContactEvent)
            .where(ContactEvent.owner_id == owner_id, ContactEvent.profile_key == key)
            .order_by(ContactEvent.occurred_on.desc(), ContactEvent.id.desc())
        )
    )


def person_out(db: Session, owner_id: uuid.UUID, key: str | None) -> PersonOut:
    person = find(db, owner_id, key) if key else None
    events = _events(db, owner_id, key) if key else []
    return PersonOut(
        profile_key=key,
        saved=person is not None,
        country=person.country if person else None,
        location=person.location if person else None,
        status=person.status if person else DEFAULT_STATUS,
        score=person.score if person else None,
        tags=list(person.tags) if person else [],
        notes=person.notes if person else None,
        next_follow_up=person.next_follow_up if person else None,
        last_contacted_on=person.last_contacted_on if person else None,
        updated_at=person.updated_at if person else None,
        events=[ContactEventOut.model_validate(e) for e in events],
    )


def _new_person(db: Session, owner_id: uuid.UUID, key: str) -> Person:
    contact_id = sync.ensure_for_key(db, owner_id, key, origin="saved_details")
    person = Person(owner_id=owner_id, profile_key=key, contact_id=contact_id, status=DEFAULT_STATUS, tags=[])
    db.add(person)
    return person


def new_person(db: Session, owner_id: uuid.UUID, key: str) -> Person:
    """A saved-details record for this person, created now (used by outreach for do-not-contact)."""
    return _new_person(db, owner_id, key)


def _location_facts(
    db: Session, owner_id: uuid.UUID, person: Person, country: str | None, city: str | None
) -> None:
    """Country and city typed in the details form are your statements about the contact (with provenance);
    clearing one withdraws it."""
    for name, old, new in (("country", person.country, country), ("city", person.location, city)):
        if (old or None) == (new or None):
            continue
        if new:
            facts.add(
                db,
                owner_id,
                [NewFact(person.contact_id, name, new, status="manually_verified", source="manual")],
            )
        else:
            facts.undo_manual(db, owner_id, person.contact_id, name)


def save(db: Session, owner_id: uuid.UUID, key: str, body: PersonIn) -> None:
    person = find(db, owner_id, key)
    if person is None:
        person = _new_person(db, owner_id, key)
        person.country = person.location = None
    _location_facts(db, owner_id, person, body.country, body.location)
    person.country = body.country
    person.location = body.location
    person.status = body.status
    person.score = body.score
    person.tags = body.tags
    person.notes = body.notes
    person.next_follow_up = body.next_follow_up
    person.last_contacted_on = body.last_contacted_on
    db.flush()


def forget(db: Session, owner_id: uuid.UUID, key: str) -> None:
    """Delete everything saved about this person: the record and the contact history. Country and city you
    entered are withdrawn from the contact (kept, superseded, in its audited history)."""
    person = find(db, owner_id, key)
    if person is not None:
        for name in ("country", "city"):
            facts.undo_manual(db, owner_id, person.contact_id, name)
    db.execute(delete(Person).where(Person.owner_id == owner_id, Person.profile_key == key))
    db.execute(delete(ContactEvent).where(ContactEvent.owner_id == owner_id, ContactEvent.profile_key == key))


def add_event(db: Session, owner_id: uuid.UUID, key: str, body: ContactEventIn) -> None:
    count = db.scalar(
        select(func.count())
        .select_from(ContactEvent)
        .where(ContactEvent.owner_id == owner_id, ContactEvent.profile_key == key)
    )
    if (count or 0) >= MAX_EVENTS:
        raise UnprocessableError(
            "people.too_many_events", f"A person can have at most {MAX_EVENTS} contacts."
        )
    person = find(db, owner_id, key)
    if person is None:
        person = _new_person(db, owner_id, key)
    db.add(
        ContactEvent(
            owner_id=owner_id,
            profile_key=key,
            contact_id=person.contact_id,
            occurred_on=body.occurred_on,
            channel=body.channel,
            direction=body.direction,
            summary=body.summary,
        )
    )
    if person.last_contacted_on is None or body.occurred_on > person.last_contacted_on:
        person.last_contacted_on = body.occurred_on
    moves = _AFTER_OUTBOUND if body.direction == "outbound" else _AFTER_INBOUND
    person.status = moves.get(person.status, person.status)
    db.flush()


def delete_event(db: Session, owner_id: uuid.UUID, event_id: uuid.UUID) -> None:
    """Remove one contact. The record's status and last-contacted date are the user's to change; the
    last-contacted date is recalculated from the remaining contacts only when it came from this one."""
    event = db.scalars(
        select(ContactEvent).where(ContactEvent.owner_id == owner_id, ContactEvent.id == event_id)
    ).first()
    if event is None:
        raise not_found()
    key, day = event.profile_key, event.occurred_on
    db.delete(event)
    db.flush()
    person = find(db, owner_id, key)
    if person is not None and person.last_contacted_on == day:
        latest = db.scalar(
            select(func.max(ContactEvent.occurred_on)).where(
                ContactEvent.owner_id == owner_id, ContactEvent.profile_key == key
            )
        )
        person.last_contacted_on = latest


def summaries(db: Session, owner_id: uuid.UUID, keys: Iterable[str | None]) -> dict[str, PersonSummary]:
    wanted = sorted({k for k in keys if k})
    found: dict[str, PersonSummary] = {}
    for start in range(0, len(wanted), _KEY_CHUNK):
        chunk = wanted[start : start + _KEY_CHUNK]
        for p in db.scalars(select(Person).where(Person.owner_id == owner_id, Person.profile_key.in_(chunk))):
            found[p.profile_key] = PersonSummary(
                country=p.country,
                status=p.status,
                score=p.score,
                tags=list(p.tags),
                next_follow_up=p.next_follow_up,
                last_contacted_on=p.last_contacted_on,
                has_notes=bool(p.notes),
            )
    return found


def with_people(db: Session, owner_id: uuid.UUID, rows: Iterable[Connection]) -> list[ConnectionOut]:
    """Result rows with what the user saved about each person."""
    rows = list(rows)
    saved = summaries(db, owner_id, (r.profile_key for r in rows))
    out = []
    for r in rows:
        item = ConnectionOut.model_validate(r)
        item.person = saved.get(r.profile_key or "")
        out.append(item)
    return out


def records(db: Session, owner_id: uuid.UUID, keys: Iterable[str | None]) -> dict[str, Person]:
    wanted = sorted({k for k in keys if k})
    found: dict[str, Person] = {}
    for start in range(0, len(wanted), _KEY_CHUNK):
        chunk = wanted[start : start + _KEY_CHUNK]
        for p in db.scalars(select(Person).where(Person.owner_id == owner_id, Person.profile_key.in_(chunk))):
            found[p.profile_key] = p
    return found


def options(db: Session, owner_id: uuid.UUID) -> PeopleOptionsOut:
    country = func.lower(Person.country)
    countries = db.execute(
        select(func.min(Person.country), func.count())
        .where(Person.owner_id == owner_id, Person.country.is_not(None))
        .group_by(country)
        .order_by(func.count().desc(), func.min(Person.country))
        .limit(200)
    ).all()
    tag = func.unnest(Person.tags).label("tag")
    inner = select(tag).where(Person.owner_id == owner_id).subquery()
    tags = db.execute(
        select(func.min(inner.c.tag), func.count())
        .group_by(func.lower(inner.c.tag))
        .order_by(func.count().desc(), func.min(inner.c.tag))
        .limit(200)
    ).all()
    return PeopleOptionsOut(
        statuses=[OptionOut(key=k, label=label) for k, label in STATUSES],
        channels=[OptionOut(key=k, label=label) for k, label in CHANNELS],
        countries=[ValueCount(value=v, count=int(n)) for v, n in countries],
        tags=[ValueCount(value=v, count=int(n)) for v, n in tags],
    )


def job_summary(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID, today: date) -> PeopleSummaryOut:
    joined = (
        select(
            func.coalesce(Person.status, DEFAULT_STATUS).label("status"),
            Person.id.is_not(None).label("saved"),
            Person.next_follow_up,
        )
        .select_from(Connection)
        .outerjoin(Person, (Person.owner_id == owner_id) & (Person.profile_key == Connection.profile_key))
        .where(Connection.owner_id == owner_id, Connection.job_id == job_id)
        .subquery()
    )
    counts = {
        k: int(n)
        for k, n in db.execute(select(joined.c.status, func.count()).group_by(joined.c.status)).all()
    }
    total = sum(counts.values())
    with_record = int(db.scalar(select(func.count()).where(joined.c.saved)) or 0)
    due = int(
        db.scalar(
            select(func.count()).where(
                joined.c.next_follow_up <= today,
                joined.c.status.not_in(["not_interested", "do_not_contact"]),
            )
        )
        or 0
    )
    in_file = select(Connection.profile_key).where(
        Connection.owner_id == owner_id, Connection.job_id == job_id, Connection.profile_key.is_not(None)
    )
    not_in_file = int(
        db.scalar(
            select(func.count())
            .select_from(Person)
            .where(Person.owner_id == owner_id, Person.profile_key.not_in(in_file))
        )
        or 0
    )
    return PeopleSummaryOut(
        connections=total,
        with_record=with_record,
        by_status=[StatusCount(key=k, label=STATUS_LABELS[k], count=counts.get(k, 0)) for k, _ in STATUSES],
        follow_ups_due=due,
        tracked_not_in_file=not_in_file,
    )

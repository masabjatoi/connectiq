"""Recording values about contacts, with provenance. Every change is audited and re-resolves the contact.

Rules enforced here (and by database constraints):
- rules and models (`inference`, `llm`) only ever produce `inferred` facts;
- your newest statement about a field replaces your older one (the older one is kept, superseded);
- nothing here overwrites a value: a fact is added, and resolution decides what the contact shows.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.base import uuid7
from app.modules.audit import service as audit
from app.modules.connections.normalize import clean_text
from app.modules.contacts import resolve
from app.modules.contacts.models import (
    FACT_STATUSES,
    FIELDS,
    GUESS_SOURCES,
    MANUAL_SOURCES,
    SOURCES,
    ContactFact,
    Evidence,
)

MAX_VALUE = 300


@dataclass(frozen=True)
class NewFact:
    contact_id: uuid.UUID
    field: str
    value: str | None
    status: str
    source: str
    note: str | None = None
    evidence_url: str | None = None
    confidence: Decimal | None = None
    actor: str = "user"


def _now() -> datetime:
    return datetime.now(UTC)


def _check(f: NewFact) -> None:
    if f.field not in FIELDS or f.status not in FACT_STATUSES or f.source not in SOURCES:
        raise ValueError("unknown field, status or source")
    if f.source in GUESS_SOURCES and f.status != "inferred":
        raise ValueError("a rule or model can only produce inferred facts")
    if f.status in ("manually_verified",) and f.source not in MANUAL_SOURCES:
        raise ValueError("only you can manually verify a value")
    if f.value is None and f.status != "unknown":
        raise ValueError("a fact without a value must be 'unknown'")


def supersede_manual(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID, field: str) -> int:
    result = db.execute(
        update(ContactFact)
        .where(
            ContactFact.owner_id == owner_id,
            ContactFact.contact_id == contact_id,
            ContactFact.field == field,
            ContactFact.source.in_(MANUAL_SOURCES),
            ContactFact.superseded_at.is_(None),
        )
        .values(superseded_at=_now())
        .execution_options(synchronize_session=False)
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def add(db: Session, owner_id: uuid.UUID, items: Sequence[NewFact]) -> list[ContactFact]:
    """Add facts and re-resolve their contacts. Values are trimmed; an empty value becomes 'unknown'."""
    created: list[ContactFact] = []
    for f in items:
        value = clean_text(f.value)
        if value is not None:
            value = value[:MAX_VALUE]
        f = NewFact(**{**f.__dict__, "value": value, "status": f.status if value is not None else "unknown"})
        _check(f)
        evidence_id = None
        if f.evidence_url:
            evidence = Evidence(id=uuid7(), owner_id=owner_id, kind="url", url=f.evidence_url[:2000])
            db.add(evidence)
            db.flush()  # the evidence row must exist before the fact that points at it
            evidence_id = evidence.id
        if f.source in MANUAL_SOURCES:
            supersede_manual(db, owner_id, f.contact_id, f.field)
        note = clean_text(f.note)
        fact = ContactFact(
            id=uuid7(),
            owner_id=owner_id,
            contact_id=f.contact_id,
            field=f.field,
            value=f.value,
            status=f.status,
            source=f.source,
            confidence=f.confidence,
            evidence_id=evidence_id,
            note=note[:1000] if note else None,
            actor=f.actor,
            observed_at=_now(),
        )
        db.add(fact)
        created.append(fact)
        audit.record(
            db,
            owner_id,
            "fact.created",
            "contact",
            f.contact_id,
            {"field": f.field, "value": f.value, "status": f.status, "source": f.source},
            actor=f.actor,
        )
    db.flush()
    resolve.refresh(db, owner_id, [f.contact_id for f in created])
    return created


def undo_manual(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID, field: str) -> int:
    """Withdraw your values for a field: it falls back to the next strongest source."""
    if field not in FIELDS:
        raise ValueError("unknown field")
    count = supersede_manual(db, owner_id, contact_id, field)
    if count:
        audit.record(db, owner_id, "fact.withdrawn", "contact", contact_id, {"field": field})
        db.flush()
        resolve.refresh(db, owner_id, [contact_id])
    return count


def current_values(
    db: Session, owner_id: uuid.UUID, contact_ids: Iterable[uuid.UUID], field: str, source: str
) -> dict[uuid.UUID, set[str]]:
    """Lower-cased current values from one source, per contact: used to skip recording the same thing twice."""
    out: dict[uuid.UUID, set[str]] = {}
    ids = list(contact_ids)
    for start in range(0, len(ids), 5000):
        for cid, value in db.execute(
            select(ContactFact.contact_id, ContactFact.value).where(
                ContactFact.owner_id == owner_id,
                ContactFact.contact_id.in_(ids[start : start + 5000]),
                ContactFact.field == field,
                ContactFact.source == source,
                ContactFact.superseded_at.is_(None),
            )
        ).all():
            out.setdefault(cid, set()).add((value or "").casefold())
    return out

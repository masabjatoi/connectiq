"""Find countries named in job titles (the person's) and company names (the company's). Deterministic and free.

A job title like "Backend Engineer, Lahore" says where the person works: an `inferred` country (and city) for the
contact, with the words found as evidence. A company name like "Telenor Pakistan" says where that company (or that
branch) is: an `inferred` headquarters country for the company, never the person's country.

Each run replaces only what an earlier run of these rules recorded: when a title changes, its old guess goes with
it. Your own values, imported values and research are never touched, and resolution keeps them ahead of a guess.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.contacts import facts, resolve
from app.modules.contacts.models import Company, Contact, ContactFact
from app.modules.enrichment import company_facts, geo

ACTOR = "rules:geo-v1"
PERSON_CONFIDENCE = Decimal("0.60")
COMPANY_CONFIDENCE = Decimal("0.50")


@dataclass
class DetectResult:
    people_found: int = 0
    people_added: int = 0
    people_removed: int = 0
    companies_found: int = 0
    companies_added: int = 0
    by_country: dict[str, int] = field(default_factory=dict)


def _now() -> datetime:
    return datetime.now(UTC)


def detect(db: Session, owner_id: uuid.UUID) -> DetectResult:
    out = DetectResult()
    contacts = db.execute(select(Contact.id, Contact.position).where(Contact.owner_id == owner_id)).all()
    held: dict[tuple[uuid.UUID, str], str | None] = {}
    for f in db.scalars(
        select(ContactFact).where(
            ContactFact.owner_id == owner_id,
            ContactFact.actor == ACTOR,
            ContactFact.superseded_at.is_(None),
        )
    ):
        held[(f.contact_id, f.field)] = f.value

    new: list[facts.NewFact] = []
    stale: list[uuid.UUID] = []
    for cid, position in contacts:
        place = geo.find(position)
        want = {"country": place.country if place else None, "city": place.city if place else None}
        if place:
            out.people_found += 1
            out.by_country[place.country] = out.by_country.get(place.country, 0) + 1
        if all(held.get((cid, k)) == v for k, v in want.items()):
            continue
        if any((cid, k) in held for k in want):
            stale.append(cid)
            if not place:
                out.people_removed += 1
        if place:
            out.people_added += 1
            note = f'Job title mentions "{place.matched}"'
            for name in ("country", "city"):
                if want[name]:
                    new.append(
                        facts.NewFact(
                            contact_id=cid,
                            field=name,
                            value=want[name],
                            status="inferred",
                            source="inference",
                            note=note,
                            confidence=PERSON_CONFIDENCE,
                            actor=ACTOR,
                        )
                    )
    for start in range(0, len(stale), 1000):
        db.execute(
            update(ContactFact)
            .where(
                ContactFact.owner_id == owner_id,
                ContactFact.actor == ACTOR,
                ContactFact.contact_id.in_(stale[start : start + 1000]),
                ContactFact.superseded_at.is_(None),
            )
            .values(superseded_at=_now())
            .execution_options(synchronize_session=False)
        )
    if new:
        facts.add(db, owner_id, new)  # also re-resolves those contacts
    gone = [c for c in stale if c not in {f.contact_id for f in new}]
    if gone:
        db.flush()
        resolve.refresh(db, owner_id, gone)

    items: list[company_facts.NewCompanyFact] = []
    for company_id, name in db.execute(
        select(Company.id, Company.name).where(Company.owner_id == owner_id)
    ).all():
        place = geo.find(name)
        if not place:
            continue
        out.companies_found += 1
        items.append(
            company_facts.NewCompanyFact(
                company_id=company_id,
                field="hq_country",
                value=place.country,
                status="inferred",
                source="inference",
                confidence=COMPANY_CONFIDENCE,
                note=f'Company name mentions "{place.matched}"',
                actor=ACTOR,
            )
        )
    out.companies_added = company_facts.add(db, owner_id, items)
    return out

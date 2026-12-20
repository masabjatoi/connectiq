"""Find countries named in company names (the company's headquarters). Deterministic and free.

A company name like "Telenor Pakistan" says where that company (or that branch) is: an `inferred` headquarters
country for the company, never the person's country.

People's countries are never guessed: a title like "Engineer, Lahore" isn't proof of where someone is. They come from
the person's public profile, research or you. Earlier versions of this rule did guess them from titles; each run
retires any such guess (kept in history). Your own values, imported values and research are never touched.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.contacts import resolve
from app.modules.contacts.models import Company, ContactFact
from app.modules.enrichment import company_facts, geo

ACTOR = "rules:geo-v1"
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
    # People's countries come only from sources (their public profile, research, you), never from a title: retire
    # whatever earlier versions of these rules guessed, keeping it in each person's history.
    guessed = list(
        db.scalars(
            select(ContactFact.contact_id)
            .where(
                ContactFact.owner_id == owner_id,
                ContactFact.actor == ACTOR,
                ContactFact.superseded_at.is_(None),
            )
            .distinct()
        )
    )
    if guessed:
        db.execute(
            update(ContactFact)
            .where(
                ContactFact.owner_id == owner_id,
                ContactFact.actor == ACTOR,
                ContactFact.superseded_at.is_(None),
            )
            .values(superseded_at=_now())
            .execution_options(synchronize_session=False)
        )
        db.flush()
        for start in range(0, len(guessed), 1000):
            resolve.refresh(db, owner_id, guessed[start : start + 1000])
        out.people_removed = len(guessed)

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

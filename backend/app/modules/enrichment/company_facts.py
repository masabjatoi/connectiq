"""Recording values about companies, with provenance, and resolving what each company shows.

The same rules as contact facts:
- rules and models (`inference`, `llm`) only produce `inferred` facts; web research produces `unverified` ones with
  the page it came from; only you can produce `manually_verified`;
- a fact is never edited: a source's newer fact replaces its own older one, and yours replaces yours;
- the company shows the strongest current value (yours, then verified, unverified, inferred; newest on a tie), and
  a field is `conflicting` when two current facts of the same strength disagree.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.base import uuid7
from app.modules.audit import service as audit
from app.modules.connections.normalize import clean_text
from app.modules.contacts.models import (
    FACT_STATUSES,
    GUESS_SOURCES,
    MANUAL_SOURCES,
    SOURCES,
    Company,
    Evidence,
)
from app.modules.enrichment.models import COMPANY_FIELDS, CompanyFact

MAX_VALUE = 600
_TIER = {"manually_verified": 4, "verified": 3, "unverified": 2, "inferred": 1}
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class NewCompanyFact:
    company_id: uuid.UUID
    field: str
    value: str | None
    status: str
    source: str
    confidence: Decimal | None = None
    note: str | None = None
    evidence_url: str | None = None
    evidence_excerpt: str | None = None
    evidence_kind: str = "url"
    actor: str = "user"


def _now() -> datetime:
    return datetime.now(UTC)


def _check(f: NewCompanyFact) -> None:
    if f.field not in COMPANY_FIELDS or f.status not in FACT_STATUSES or f.source not in SOURCES:
        raise ValueError("unknown field, status or source")
    if f.source in GUESS_SOURCES and f.status != "inferred":
        raise ValueError("a rule or model can only produce inferred facts")
    if f.status == "manually_verified" and f.source not in MANUAL_SOURCES:
        raise ValueError("only you can manually verify a value")
    if f.value is None and f.status != "unknown":
        raise ValueError("a fact without a value must be 'unknown'")


def _tier(f: CompanyFact) -> int:
    if f.status == "unknown":
        return 4 if f.source in MANUAL_SOURCES else 0
    return _TIER[f.status]


def _same(a: str | None, b: str | None) -> bool:
    return " ".join((a or "").split()).casefold() == " ".join((b or "").split()).casefold()


def current(db: Session, owner_id: uuid.UUID, company_ids: Sequence[uuid.UUID]) -> list[CompanyFact]:
    out: list[CompanyFact] = []
    ids = list(dict.fromkeys(company_ids))
    for start in range(0, len(ids), 1000):
        out.extend(
            db.scalars(
                select(CompanyFact).where(
                    CompanyFact.owner_id == owner_id,
                    CompanyFact.company_id.in_(ids[start : start + 1000]),
                    CompanyFact.superseded_at.is_(None),
                )
            )
        )
    return out


def add(db: Session, owner_id: uuid.UUID, items: Sequence[NewCompanyFact]) -> int:
    """Add facts, replacing each source's own older fact for the field, then re-resolve. Returns facts added.

    A fact equal to the one the same source already holds is skipped, so running research again adds nothing.
    """
    if not items:
        return 0
    ids = list({f.company_id for f in items})
    held: dict[tuple[uuid.UUID, str, str, str], CompanyFact] = {
        (f.company_id, f.field, f.source, f.actor): f for f in current(db, owner_id, ids)
    }
    added = 0
    for f in items:
        value = clean_text(f.value)
        if value is not None:
            value = value[:MAX_VALUE]
        f = NewCompanyFact(
            **{**f.__dict__, "value": value, "status": f.status if value is not None else "unknown"}
        )
        _check(f)
        actor_key = "user" if f.source in MANUAL_SOURCES else f.actor
        old = held.get((f.company_id, f.field, f.source, actor_key))
        if old is not None and _same(old.value, f.value) and old.status == f.status:
            continue
        if old is not None:
            old.superseded_at = _now()
        evidence_id = None
        if f.evidence_url or f.evidence_excerpt:
            evidence = Evidence(
                id=uuid7(),
                owner_id=owner_id,
                kind=f.evidence_kind if f.evidence_url is None else "url",
                url=f.evidence_url[:2000] if f.evidence_url else None,
                excerpt=(f.evidence_excerpt or "")[:1000] or None,
            )
            db.add(evidence)
            evidence_id = evidence.id
        note = clean_text(f.note)
        fact = CompanyFact(
            id=uuid7(),
            owner_id=owner_id,
            company_id=f.company_id,
            field=f.field,
            value=f.value,
            status=f.status,
            source=f.source,
            confidence=f.confidence,
            evidence_id=evidence_id,
            note=note[:1000] if note else None,
            actor=actor_key,
            observed_at=_now(),
        )
        db.add(fact)
        held[(f.company_id, f.field, f.source, actor_key)] = fact
        added += 1
        audit.record(
            db,
            owner_id,
            "company_fact.created",
            "company",
            f.company_id,
            {"field": f.field, "value": f.value, "status": f.status, "source": f.source},
            actor=actor_key,
        )
    db.flush()
    refresh(db, owner_id, ids)
    return added


def withdraw(db: Session, owner_id: uuid.UUID, company_id: uuid.UUID, field: str, *, actor: str) -> int:
    """Withdraw one source's current facts for a field (yours when actor is "user"); the next strongest shows."""
    result = db.execute(
        update(CompanyFact)
        .where(
            CompanyFact.owner_id == owner_id,
            CompanyFact.company_id == company_id,
            CompanyFact.field == field,
            CompanyFact.actor == actor,
            CompanyFact.superseded_at.is_(None),
        )
        .values(superseded_at=_now())
        .execution_options(synchronize_session=False)
    )
    count = int(result.rowcount or 0)  # type: ignore[attr-defined]
    if count:
        audit.record(
            db, owner_id, "company_fact.withdrawn", "company", company_id, {"field": field}, actor=actor
        )
        db.flush()
        db.expire_all()
        refresh(db, owner_id, [company_id])
    return count


def resolve(facts: Sequence[CompanyFact]) -> dict[str, tuple[str | None, str]]:
    """field -> (value, state) from one company's current facts."""
    by_field: dict[str, list[CompanyFact]] = defaultdict(list)
    for f in facts:
        by_field[f.field].append(f)
    out: dict[str, tuple[str | None, str]] = {}
    for name, items in by_field.items():
        items.sort(key=lambda f: (_tier(f), f.observed_at or _EPOCH), reverse=True)
        best = items[0]
        if best.status == "unknown":
            out[name] = (None, "unknown")
            continue
        rivals = [
            f for f in items[1:] if _tier(f) == _tier(best) and f.value and not _same(f.value, best.value)
        ]
        out[name] = (best.value, "conflicting" if rivals else best.status)
    return out


def _domain(website: str | None) -> str | None:
    if not website:
        return None
    raw = website if "://" in website else f"https://{website}"
    host = (urlparse(raw).hostname or "").lower()
    return host.removeprefix("www.") or None


def refresh(db: Session, owner_id: uuid.UUID, company_ids: Sequence[uuid.UUID]) -> None:
    facts: dict[uuid.UUID, list[CompanyFact]] = defaultdict(list)
    for f in current(db, owner_id, company_ids):
        facts[f.company_id].append(f)
    ids = list(dict.fromkeys(company_ids))
    for start in range(0, len(ids), 1000):
        for c in db.scalars(
            select(Company).where(Company.owner_id == owner_id, Company.id.in_(ids[start : start + 1000]))
        ):
            resolved = resolve(facts[c.id])
            status: dict[str, str] = {}
            values: dict[str, Any] = {}
            for name in COMPANY_FIELDS:
                value, state = resolved.get(name, (None, "unknown"))
                values[name] = value
                status[name] = state
            c.industry = values["industry"]
            c.hq_country = values["hq_country"]
            c.website = values["website"]
            c.domain = _domain(values["website"])
            c.size_band = values["size_band"]
            c.description = values["description"]
            c.field_status = status
            if any(s in ("manually_verified", "verified") for s in status.values()):
                c.last_verified_at = max(
                    (f.observed_at for f in facts[c.id] if f.status in ("manually_verified", "verified")),
                    default=c.last_verified_at,
                )
    db.flush()

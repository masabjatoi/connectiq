"""Which value a contact shows for each field, and how sure we are of it.

Candidates for a field are the contact's current facts plus, for imported fields, the value in the person's newest
import row (an implicit `import` / `unverified` candidate, so imported data is never copied twice). When that row leaves
a field blank, the newest earlier import with a value stands in: a blank in a newer export never erases a value.

Precedence, strongest first: manually verified > verified > unverified > inferred. Within a tier the newest wins.
A field is `conflicting` when a *newer* candidate of tier unverified or above disagrees with the winner: the winner
is still shown, nothing is overwritten, and you decide. A field with no value from any source is `unknown`.
Confidence never changes a tier: a guess with confidence 0.99 is still a guess.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.db.base import uuid7
from app.modules.connections.models import Connection
from app.modules.connections.normalize import clean_text, company_key
from app.modules.contacts.models import (
    FIELDS,
    IMPORTED_FIELDS,
    MANUAL_SOURCES,
    Company,
    Contact,
    ContactFact,
    ImportBatch,
)
from app.modules.enrichment import geo
from app.modules.jobs.models import ProcessingJob

_TIER = {"manually_verified": 4, "verified": 3, "unverified": 2, "inferred": 1}
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_CHUNK = 1000


@dataclass(frozen=True)
class Candidate:
    value: str | None
    status: str  # a fact status (manually_verified, verified, unverified, inferred, unknown)
    source: str
    observed_at: datetime
    fact_id: uuid.UUID | None = None
    confidence: Decimal | None = None
    note: str | None = None


@dataclass(frozen=True)
class Resolution:
    value: str | None
    state: str  # one of FIELD_STATES
    winner: Candidate | None
    rivals: tuple[Candidate, ...] = field(default=())


def tier(c: Candidate) -> int:
    if c.status == "unknown":
        # "Unknown" is only strong when you said it ("I checked: not known").
        return 4 if c.source in MANUAL_SOURCES else 2
    return _TIER[c.status]


def same_value(field_name: str, a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a is b
    if field_name == "company":
        return company_key(a) == company_key(b)
    if field_name == "city":
        return (geo.standard_city(a) or a).casefold() == (geo.standard_city(b) or b).casefold()
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def resolve_field(field_name: str, candidates: Sequence[Candidate]) -> Resolution:
    if not candidates:
        return Resolution(None, "unknown", None)
    winner = max(candidates, key=lambda c: (tier(c), c.observed_at))
    rivals = tuple(
        c
        for c in candidates
        if c is not winner
        and c.value is not None
        and tier(c) >= 2
        and c.observed_at > winner.observed_at
        and not same_value(field_name, c.value, winner.value)
    )
    if rivals:
        state = "conflicting"
    elif winner.value is None:
        state = "unknown"
    else:
        state = winner.status
    return Resolution(winner.value, state, winner, rivals)


def fact_candidate(f: ContactFact) -> Candidate:
    return Candidate(
        value=f.value,
        status=f.status,
        source=f.source,
        observed_at=f.observed_at,
        fact_id=f.id,
        confidence=f.confidence,
        note=f.note,
    )


def import_candidates(row: Any, observed_at: datetime | None) -> dict[str, Candidate]:
    """The implicit candidates of an import row (a Connection or a row with the same attributes)."""
    at = observed_at or _EPOCH
    out: dict[str, Candidate] = {}
    for name in IMPORTED_FIELDS:
        value = clean_text(getattr(row, name))
        if value:
            out[name] = Candidate(value=value, status="unverified", source="import", observed_at=at)
    return out


_EARLIER_SQL = """
SELECT DISTINCT ON (c.contact_id) c.contact_id, c.{column}, c.company_key,
       COALESCE(b.applied_at, j.finished_at) AS observed_at
FROM connections c
JOIN processing_jobs j ON j.id = c.job_id AND j.status = 'completed'
JOIN uploads u ON u.id = j.upload_id
LEFT JOIN import_batches b ON b.job_id = j.id
WHERE c.owner_id = :owner AND c.contact_id = ANY(:ids) AND NULLIF(BTRIM(c.{column}), '') IS NOT NULL
ORDER BY c.contact_id, u.created_at DESC, j.id DESC
"""


@dataclass(frozen=True)
class Imported:
    """A contact's imported candidates, and the company key that goes with an imported company."""

    candidates: dict[str, Candidate]
    company_key: str | None = None


def imported_for(db: Session, owner_id: uuid.UUID, contacts: Sequence[Contact]) -> dict[uuid.UUID, Imported]:
    """Each contact's imported values: its newest import row, and for a field that row leaves blank, the newest
    earlier import that had one. A blank in a newer export never erases what an older export said; the value keeps
    the date of the import it came from, so its age stays visible."""
    latest = latest_rows(db, [c.latest_connection_id for c in contacts if c.latest_connection_id])
    out: dict[uuid.UUID, Imported] = {}
    missing: dict[str, list[uuid.UUID]] = defaultdict(list)
    for contact in contacts:
        row_at = latest.get(contact.latest_connection_id) if contact.latest_connection_id else None
        if row_at is None:
            out[contact.id] = Imported({})
            continue
        row, observed = row_at
        candidates = import_candidates(row, observed)
        out[contact.id] = Imported(candidates, row.company_key if "company" in candidates else None)
        for name in IMPORTED_FIELDS:
            if name not in candidates:
                missing[name].append(contact.id)
    for name, ids in missing.items():
        for start in range(0, len(ids), _CHUNK):
            rows = db.execute(
                text(_EARLIER_SQL.format(column=name)),
                {"owner": owner_id, "ids": ids[start : start + _CHUNK]},
            ).all()
            for contact_id, raw, key, observed in rows:
                value = clean_text(raw)
                if not value:
                    continue
                prev = out[contact_id]
                candidates = prev.candidates | {
                    name: Candidate(
                        value=value, status="unverified", source="import", observed_at=observed or _EPOCH
                    )
                }
                out[contact_id] = Imported(candidates, key if name == "company" else prev.company_key)
    return out


def candidates_for(
    facts: Iterable[ContactFact], imported: dict[str, Candidate]
) -> dict[str, list[Candidate]]:
    by_field: dict[str, list[Candidate]] = defaultdict(list)
    for name, c in imported.items():
        by_field[name].append(c)
    for f in facts:
        by_field[f.field].append(fact_candidate(f))
    return by_field


def resolve_all(facts: Iterable[ContactFact], imported: dict[str, Candidate]) -> dict[str, Resolution]:
    by_field = candidates_for(facts, imported)
    return {name: resolve_field(name, by_field.get(name, [])) for name in FIELDS}


def current_facts(db: Session, owner_id: uuid.UUID, contact_ids: Sequence[uuid.UUID]) -> list[ContactFact]:
    return list(
        db.scalars(
            select(ContactFact).where(
                ContactFact.owner_id == owner_id,
                ContactFact.contact_id.in_(contact_ids),
                ContactFact.superseded_at.is_(None),
            )
        )
    )


def latest_rows(
    db: Session, latest_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, tuple[Connection, datetime | None]]:
    """Newest import row per id, with the time its import was applied (the import's observation time)."""
    if not latest_ids:
        return {}
    rows = db.execute(
        select(Connection, ImportBatch.applied_at, ProcessingJob.finished_at)
        .join(ProcessingJob, ProcessingJob.id == Connection.job_id)
        .outerjoin(ImportBatch, ImportBatch.job_id == Connection.job_id)
        .where(Connection.id.in_(latest_ids))
    ).all()
    return {conn.id: (conn, applied or finished) for conn, applied, finished in rows}


def _company_ids(db: Session, owner_id: uuid.UUID, names: dict[str, str]) -> dict[str, uuid.UUID]:
    """Company id per company key, creating companies that don't exist yet (named by the given spelling)."""
    if not names:
        return {}
    found = {
        key: cid
        for key, cid in db.execute(
            select(Company.company_key, Company.id).where(
                Company.owner_id == owner_id, Company.company_key.in_(list(names))
            )
        ).all()
    }
    for key, name in names.items():
        if key not in found:
            company = Company(id=uuid7(), owner_id=owner_id, company_key=key, name=name)
            db.add(company)
            found[key] = company.id
    db.flush()
    return found


def refresh(db: Session, owner_id: uuid.UUID, contact_ids: Sequence[uuid.UUID] | None = None) -> int:
    """Recompute the resolved values and field states of these contacts (all of the owner's when None)."""
    if contact_ids is None:
        contact_ids = list(db.scalars(select(Contact.id).where(Contact.owner_id == owner_id)))
    ids = list(dict.fromkeys(contact_ids))
    for start in range(0, len(ids), _CHUNK):
        _refresh_chunk(db, owner_id, ids[start : start + _CHUNK])
    return len(ids)


def _refresh_chunk(db: Session, owner_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    contacts = list(db.scalars(select(Contact).where(Contact.owner_id == owner_id, Contact.id.in_(ids))))
    latest = latest_rows(db, [c.latest_connection_id for c in contacts if c.latest_connection_id])
    imported_by_contact = imported_for(db, owner_id, contacts)
    facts: dict[uuid.UUID, list[ContactFact]] = defaultdict(list)
    for f in current_facts(db, owner_id, ids):
        facts[f.contact_id].append(f)

    updates: list[dict[str, Any]] = []
    company_names: dict[str, str] = {}
    pending: list[tuple[dict[str, Any], str | None]] = []
    for contact in contacts:
        row, observed = (None, None)
        if contact.latest_connection_id in latest:
            row, observed = latest[contact.latest_connection_id]
        imported = imported_by_contact[contact.id]
        resolved = resolve_all(facts[contact.id], imported.candidates)
        city = geo.standard_city(resolved["city"].value)  # None for a province such as "Punjab"
        values: dict[str, Any] = {
            "id": contact.id,
            "position": resolved["position"].value,
            "company_name": resolved["company"].value,
            "email": resolved["email"].value,
            "country": resolved["country"].value,
            "city": city,
            "field_status": {name: r.state for name, r in resolved.items()}
            | ({"city": "unknown"} if city is None and resolved["city"].value else {}),
        }
        if row is not None:
            values.update(
                first_name=row.first_name,
                last_name=row.last_name,
                full_name=row.full_name,
                profile_url=row.profile_url or contact.profile_url,
                connected_on=row.connected_on,
            )
        full_name = values.get("full_name", contact.full_name)
        values["search_text"] = " ".join(
            filter(None, (full_name, values["company_name"], values["position"]))
        ).lower()
        # Company: an imported company uses the row's key; a value you entered gets its own key.
        winner = resolved["company"].winner
        key = None
        if winner is not None and winner.value:
            key = (
                imported.company_key or company_key(winner.value)
                if winner.source == "import"
                else company_key(winner.value)
            )
            if key:
                company_names.setdefault(key, winner.value)
        pending.append((values, key))

    company_ids = _company_ids(db, owner_id, company_names)
    for values, key in pending:
        values["company_id"] = company_ids.get(key) if key else None
        updates.append(values)
    if updates:
        db.execute(update(Contact), updates)
        for contact in contacts:
            db.expire(contact)  # the bulk update bypassed these loaded objects

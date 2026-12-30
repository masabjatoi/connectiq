"""Keep canonical contacts and companies in step with imports.

`after_import` runs inside the transaction that finishes a processing job: it records the import batch, creates the
companies and contacts the file introduces (never a second contact for a known profile URL), links every import row
to its contact, and points each contact at its newest import row. Rows without a profile URL are left unlinked:
names are never used to merge people.

`repoint` re-chooses each contact's newest import row after rows disappear (an upload deleted). A contact whose
imports are all gone keeps its last known values: deleting a file never deletes a person.
"""

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from sqlalchemy import insert, select, text, update
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.base import uuid7
from app.modules.audit import service as audit
from app.modules.connections.models import Connection
from app.modules.contacts import resolve
from app.modules.contacts.models import FIELDS, Company, Contact, ImportBatch
from app.modules.jobs.models import ProcessingJob
from app.modules.uploads.models import Upload

log = get_logger(__name__)
_CHUNK = 5000
_TRACKED_CHANGES = ("position", "company_key", "email")


def _now() -> datetime:
    return datetime.now(UTC)


def profile_url_for_key(key: str) -> str:
    """The canonical URL for a profile key (`in/<slug>`), the same form normalize_profile_url produces."""
    prefix, _, slug = key.partition("/")
    return f"https://www.linkedin.com/{prefix}/{quote(slug, safe='-_.~')}"


def ensure_for_keys(
    db: Session, owner_id: uuid.UUID, keys: list[str], *, origin: str
) -> dict[str, uuid.UUID]:
    """Contact id per profile key, creating a contact (URL only) for people no import has introduced yet.
    A later import that contains the person fills in the rest; it never makes a second contact."""
    wanted = sorted(set(keys))
    found = _contact_ids_by_key(db, owner_id, wanted)
    new: list[dict[str, Any]] = [
        {
            "id": uuid7(),
            "owner_id": owner_id,
            "profile_key": k,
            "profile_url": profile_url_for_key(k),
            "field_status": {name: "unknown" for name in FIELDS},
            "search_text": "",
        }
        for k in wanted
        if k not in found
    ]
    for start in range(0, len(new), _CHUNK):
        db.execute(insert(Contact), new[start : start + _CHUNK])
    for item in new:
        found[item["profile_key"]] = item["id"]
    if new:
        audit.record(
            db,
            owner_id,
            "contacts.created",
            "contact",
            None,
            {"from": origin, "count": len(new)},
            actor="system",
        )
    return found


def ensure_for_key(db: Session, owner_id: uuid.UUID, key: str, *, origin: str) -> uuid.UUID:
    return ensure_for_keys(db, owner_id, [key], origin=origin)[key]


def _ensure_companies(db: Session, owner_id: uuid.UUID, spellings: dict[str, Counter[str]]) -> None:
    keys = list(spellings)
    existing: set[str] = set()
    for start in range(0, len(keys), _CHUNK):
        existing.update(
            db.scalars(
                select(Company.company_key).where(
                    Company.owner_id == owner_id, Company.company_key.in_(keys[start : start + _CHUNK])
                )
            )
        )
    new = [
        {"id": uuid7(), "owner_id": owner_id, "company_key": k, "name": spellings[k].most_common(1)[0][0]}
        for k in keys
        if k not in existing
    ]
    for start in range(0, len(new), _CHUNK):
        db.execute(insert(Company), new[start : start + _CHUNK])


def _contact_ids_by_key(db: Session, owner_id: uuid.UUID, keys: list[str]) -> dict[str, uuid.UUID]:
    found: dict[str, uuid.UUID] = {}
    for start in range(0, len(keys), _CHUNK):
        for key, cid in db.execute(
            select(Contact.profile_key, Contact.id).where(
                Contact.owner_id == owner_id, Contact.profile_key.in_(keys[start : start + _CHUNK])
            )
        ).all():
            if key is not None:
                found[key] = cid
    return found


def _latest_values(db: Session, contact_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[Any, ...]]:
    """The tracked values of each contact's current newest import row."""
    out: dict[uuid.UUID, tuple[Any, ...]] = {}
    for start in range(0, len(contact_ids), _CHUNK):
        rows = db.execute(
            select(Contact.id, Connection.position, Connection.company_key, Connection.email)
            .join(Connection, Connection.id == Contact.latest_connection_id)
            .where(Contact.id.in_(contact_ids[start : start + _CHUNK]))
        ).all()
        out.update({r[0]: tuple(r[1:]) for r in rows})
    return out


def after_import(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> ImportBatch:
    """Call after the job's rows are inserted and the job is marked completed (same transaction)."""
    db.flush()
    job = db.get(ProcessingJob, job_id)
    assert job is not None and job.status == "completed"
    upload = db.get(Upload, job.upload_id)
    batch = db.scalars(select(ImportBatch).where(ImportBatch.job_id == job_id)).first()
    if batch is None:
        batch = ImportBatch(id=uuid7(), owner_id=owner_id, kind="connections", job_id=job_id)
        db.add(batch)
    batch.source_filename = upload.original_filename if upload else None
    batch.uploaded_at = upload.created_at if upload else None
    batch.status, batch.removed_at, batch.applied_at = "applied", None, _now()

    rows = db.execute(
        select(
            Connection.profile_key,
            Connection.profile_url,
            Connection.company,
            Connection.company_key,
            Connection.first_name,
            Connection.last_name,
            Connection.full_name,
        ).where(Connection.job_id == job_id)
    ).all()

    spellings: dict[str, Counter[str]] = {}
    for r in rows:
        if r.company_key and r.company:
            spellings.setdefault(r.company_key, Counter())[r.company] += 1
    _ensure_companies(db, owner_id, spellings)

    by_key = {r.profile_key: r for r in rows if r.profile_key}
    keys = sorted(by_key)
    existing = _contact_ids_by_key(db, owner_id, keys)
    previous = _latest_values(db, list(existing.values()))
    new_contacts = [
        {
            "id": uuid7(),
            "owner_id": owner_id,
            "profile_key": k,
            "profile_url": by_key[k].profile_url or profile_url_for_key(k),
            "first_name": by_key[k].first_name,
            "last_name": by_key[k].last_name,
            "full_name": by_key[k].full_name,
            "field_status": {},
            "search_text": "",
        }
        for k in keys
        if k not in existing
    ]
    for start in range(0, len(new_contacts), _CHUNK):
        db.execute(insert(Contact), new_contacts[start : start + _CHUNK])

    db.execute(
        update(Connection)
        .where(Connection.job_id == job_id, Connection.profile_key.is_not(None))
        .values(
            contact_id=select(Contact.id)
            .where(Contact.owner_id == owner_id, Contact.profile_key == Connection.profile_key)
            .scalar_subquery()
        ),
        execution_options={"synchronize_session": False},
    )
    db.flush()
    contact_ids = [c["id"] for c in new_contacts] + list(existing.values())
    repoint(db, owner_id, contact_ids)

    # What changed for people already known, judged on their newest import row before and after.
    now_values = _latest_values(db, list(previous))
    changes = dict.fromkeys(("position", "company", "email"), 0)
    for cid, before in previous.items():
        after = now_values.get(cid)
        if after is None:
            continue
        for name, old, new in zip(_TRACKED_CHANGES, before, after, strict=True):
            if (old or None) != (new or None):
                changes["company" if name == "company_key" else name] += 1

    batch.rows = len(rows)
    batch.contacts_new = len(new_contacts)
    batch.contacts_existing = len(existing)
    batch.rows_unlinked = sum(1 for r in rows if not r.profile_key)
    batch.changes = changes
    audit.record(
        db,
        owner_id,
        "import.applied",
        "import_batch",
        batch.id,
        {
            "kind": "connections",
            "rows": batch.rows,
            "contacts_new": batch.contacts_new,
            "contacts_existing": batch.contacts_existing,
            "rows_unlinked": batch.rows_unlinked,
            "changes": changes,
        },
        actor="system",
    )
    db.flush()
    log.info(
        "contacts.synced",
        job_id=str(job_id),
        new=batch.contacts_new,
        existing=batch.contacts_existing,
        unlinked=batch.rows_unlinked,
    )
    # People from an imported LinkedIn archive who weren't contacts yet may be now (Phase 7).
    from app.modules.archive import service as archive  # imported here: archive depends on contacts
    from app.modules.enrichment import countries  # imported here: enrichment depends on contacts
    from app.modules.founders import service as founders  # imported here: founders depends on contacts

    countries.detect(db, owner_id)
    archive.rematch(db, owner_id)
    founders.sync(db, owner_id)
    return batch


_REPOINT_SQL = """
WITH ranked AS (
    SELECT c.contact_id,
           first_value(c.id) OVER w_desc AS latest_id,
           first_value(b.id) OVER w_desc AS last_batch,
           first_value(b.id) OVER w_asc AS first_batch,
           row_number() OVER w_desc AS rn
    FROM connections c
    JOIN processing_jobs j ON j.id = c.job_id AND j.status = 'completed'
    JOIN uploads u ON u.id = j.upload_id
    LEFT JOIN import_batches b ON b.job_id = j.id
    WHERE c.owner_id = :owner AND c.contact_id IS NOT NULL {only}
    WINDOW w_desc AS (PARTITION BY c.contact_id ORDER BY u.created_at DESC, j.id DESC),
           w_asc AS (PARTITION BY c.contact_id ORDER BY u.created_at ASC, j.id ASC
                     ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
)
UPDATE contacts SET latest_connection_id = ranked.latest_id,
                    last_seen_batch_id = ranked.last_batch,
                    first_seen_batch_id = ranked.first_batch
FROM ranked
WHERE contacts.id = ranked.contact_id AND ranked.rn = 1
"""


def repoint(db: Session, owner_id: uuid.UUID, contact_ids: list[uuid.UUID] | None = None) -> None:
    """Point contacts at their newest remaining import row (by upload order), then re-resolve their values."""
    db.flush()
    if contact_ids is None:
        db.execute(text(_REPOINT_SQL.format(only="")), {"owner": owner_id})
    else:
        for start in range(0, len(contact_ids), _CHUNK):
            db.execute(
                text(_REPOINT_SQL.format(only="AND c.contact_id = ANY(:ids)")),
                {"owner": owner_id, "ids": contact_ids[start : start + _CHUNK]},
            )
    db.expire_all()
    resolve.refresh(db, owner_id, contact_ids)


def before_upload_deleted(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> None:
    """Mark the job's import batch removed. Its record and counts stay as import history."""
    batch = db.scalars(
        select(ImportBatch).where(ImportBatch.owner_id == owner_id, ImportBatch.job_id == job_id)
    ).first()
    if batch is not None:
        batch.status, batch.removed_at = "removed", _now()
        audit.record(db, owner_id, "import.removed", "import_batch", batch.id)


def after_upload_deleted(db: Session, owner_id: uuid.UUID) -> None:
    """The upload's rows are gone: re-point the contacts that pointed at them."""
    db.flush()
    orphans = list(
        db.scalars(
            select(Contact.id).where(Contact.owner_id == owner_id, Contact.latest_connection_id.is_(None))
        )
    )
    if orphans:
        repoint(db, owner_id, orphans)

"""Import job applications, saved jobs and saved posts from a LinkedIn archive into the career tables.

Idempotent: each job and post is keyed by its LinkedIn id (`external_key`); one that is already tracked, by an
import or by hand, is left exactly as it is. A job you both saved and applied to becomes one application.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.base import uuid7
from app.modules.archive.reader import JobRow, SavedRow
from app.modules.career.models import Opportunity, ResumeVersion, SavedItem
from app.modules.career.service import company_id_for, external_key


def _job_key(j: JobRow) -> str | None:
    return external_key(j.url) or (f"url:{j.url}" if j.url else None)


def _existing(db: Session, model: Any, owner_id: uuid.UUID, keys: set[str]) -> set[str]:
    if not keys:
        return set()
    return set(
        db.scalars(select(model.external_key).where(model.owner_id == owner_id, model.external_key.in_(keys)))
    )


def _plan(
    applications: list[JobRow], saved_jobs: list[JobRow]
) -> tuple[dict[str, JobRow], dict[str, JobRow]]:
    """Unique applications and saved jobs by key; a saved job you applied to is only an application."""
    applied: dict[str, JobRow] = {}
    for j in applications:
        k = _job_key(j)
        if k and k not in applied:
            applied[k] = j
    saved: dict[str, JobRow] = {}
    for j in saved_jobs:
        k = _job_key(j)
        if k and k not in applied and k not in saved:
            saved[k] = j
    return applied, saved


def preview(
    db: Session,
    owner_id: uuid.UUID,
    applications: list[JobRow],
    saved_jobs: list[JobRow],
    saved_items: list[SavedRow],
) -> dict[str, int]:
    applied, saved = _plan(applications, saved_jobs)
    known_jobs = _existing(db, Opportunity, owner_id, set(applied) | set(saved))
    item_keys = {external_key(i.url) or f"url:{i.url}" for i in saved_items}
    known_items = _existing(db, SavedItem, owner_id, item_keys)
    resumes = {j.resume.lower() for j in applied.values() if j.resume}
    known_resumes = (
        set(
            db.scalars(
                select(func.lower(ResumeVersion.name)).where(
                    ResumeVersion.owner_id == owner_id, func.lower(ResumeVersion.name).in_(resumes)
                )
            )
        )
        if resumes
        else set()
    )
    return {
        "applications": len(applied),
        "new_applications": len(set(applied) - known_jobs),
        "saved_jobs": len(saved),
        "new_saved_jobs": len(set(saved) - known_jobs),
        "saved_also_applied": len({_job_key(j) for j in saved_jobs} & set(applied)),
        "saved_posts": len(item_keys),
        "new_saved_posts": len(item_keys - known_items),
        "resumes": len(resumes),
        "new_resumes": len(resumes - known_resumes),
    }


def has_new(p: dict[str, int] | None) -> bool:
    return bool(p) and any(p.get(k, 0) for k in ("new_applications", "new_saved_jobs", "new_saved_posts"))  # type: ignore[union-attr]


def _resume_ids(db: Session, owner_id: uuid.UUID, names: set[str]) -> dict[str, uuid.UUID]:
    """Resume id by lower-cased name, adding the names LinkedIn lists that you don't have yet."""
    if not names:
        return {}
    by_lower = {n.lower(): n for n in names}
    found = dict(
        db.execute(
            select(func.lower(ResumeVersion.name), ResumeVersion.id).where(
                ResumeVersion.owner_id == owner_id, func.lower(ResumeVersion.name).in_(list(by_lower))
            )
        ).all()
    )
    for low, name in by_lower.items():
        if low not in found:
            r = ResumeVersion(
                id=uuid7(),
                owner_id=owner_id,
                name=name[:120],
                source="linkedin_archive",
                notes="The file name LinkedIn recorded for an application. Add a link to the file if you like.",
            )
            db.add(r)
            found[low] = r.id
    db.flush()
    return found


def _day(when: datetime | None) -> Any:
    return when.date() if when else None


def apply(
    db: Session,
    owner_id: uuid.UUID,
    applications: list[JobRow],
    saved_jobs: list[JobRow],
    saved_items: list[SavedRow],
) -> dict[str, int]:
    applied, saved = _plan(applications, saved_jobs)
    resume_ids = _resume_ids(db, owner_id, {j.resume for j in applied.values() if j.resume})
    companies: dict[str, uuid.UUID | None] = {}

    def company(name: str | None) -> uuid.UUID | None:
        if not name:
            return None
        if name not in companies:
            companies[name] = company_id_for(db, owner_id, name)
        return companies[name]

    rows: list[dict[str, Any]] = []
    for key, j in applied.items():
        rows.append(
            {
                "id": uuid7(),
                "owner_id": owner_id,
                "kind": "job",
                "title": j.title,
                "company_name": j.company,
                "company_id": company(j.company),
                "source_url": j.url,
                "external_key": key,
                "status": "applied",
                "application_method": "linkedin",
                "resume_version_id": resume_ids.get(j.resume.lower()) if j.resume else None,
                "discovered_on": _day(j.when),
                "applied_on": _day(j.when),
                "source": "linkedin_archive",
            }
        )
    for key, j in saved.items():
        rows.append(
            {
                "id": uuid7(),
                "owner_id": owner_id,
                "kind": "job",
                "title": j.title,
                "company_name": j.company,
                "company_id": company(j.company),
                "source_url": j.url,
                "external_key": key,
                "status": "saved",
                "application_method": None,
                "resume_version_id": None,
                "discovered_on": _day(j.when),
                "applied_on": None,
                "source": "linkedin_archive",
            }
        )
    added_apps = added_saved = 0
    if rows:
        done = (
            db.execute(
                insert(Opportunity)
                .values(rows)
                .on_conflict_do_nothing(
                    index_elements=["owner_id", "external_key"],
                    index_where=Opportunity.external_key.is_not(None),
                )
                .returning(Opportunity.status)
            )
            .scalars()
            .all()
        )
        added_apps = sum(1 for s in done if s == "applied")
        added_saved = sum(1 for s in done if s == "saved")

    items: dict[str, SavedRow] = {}
    for it in saved_items:
        items.setdefault(external_key(it.url) or f"url:{it.url}", it)
    added_items = 0
    if items:
        added_items = len(
            db.execute(
                insert(SavedItem)
                .values(
                    [
                        {
                            "id": uuid7(),
                            "owner_id": owner_id,
                            "kind": "post",
                            "url": it.url,
                            "external_key": key,
                            "saved_at": it.when,
                            "source": "linkedin_archive",
                        }
                        for key, it in items.items()
                    ]
                )
                .on_conflict_do_nothing(
                    index_elements=["owner_id", "external_key"],
                    index_where=SavedItem.external_key.is_not(None),
                )
                .returning(SavedItem.id)
            ).all()
        )
    return {
        "applications_added": added_apps,
        "saved_jobs_added": added_saved,
        "saved_posts_added": added_items,
        "already_tracked": len(rows) - added_apps - added_saved + len(items) - added_items,
    }

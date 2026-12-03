"""Category fixes made by the user.

A fix is saved per person: the owner and the normalized profile URL (`profile_key`). It replaces the person's
categories in every job of that owner, and `apply_saved` applies it to files processed later. The rules' own
answer stays in `auto_categories`, so a fix can be undone. A connection without a profile URL can't be
recognised in another file; its fix applies to that row only.

Category counts in each job's summary are recalculated after every change.
"""

import uuid
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.connections.models import CategoryOverride, Connection
from app.modules.connections.rules import CATEGORY_KEYS
from app.modules.jobs.models import ProcessingJob

MAX_CATEGORIES = 5
_ALONE = {"other", "unknown"}
_KEY_CHUNK = 5000


class CategoryFix(BaseModel):
    categories: list[str] = Field(min_length=1, max_length=MAX_CATEGORIES)

    @field_validator("categories")
    @classmethod
    def _valid(cls, value: list[str]) -> list[str]:
        if any(v not in CATEGORY_KEYS for v in value):
            raise ValueError("Unknown category.")
        chosen = set(value)
        if chosen & _ALONE and len(chosen) > 1:
            raise ValueError("Other and Unknown can't be combined with other categories.")
        return [k for k in CATEGORY_KEYS if k in chosen]  # one stable order everywhere


class TitleFix(CategoryFix):
    title: str = Field(min_length=1, max_length=300)


def _normalized_title(value: str) -> str:
    return " ".join(value.split()).lower()


def _title_column() -> Any:
    return func.lower(func.regexp_replace(func.btrim(Connection.position), r"\s+", " ", "g"))


def recount(session: Session, job_ids: Iterable[uuid.UUID]) -> None:
    """Rewrite the category counts of these jobs from their connections."""
    for job_id in set(job_ids):
        category = func.unnest(Connection.categories).label("category")
        inner = select(category).where(Connection.job_id == job_id).subquery()
        counts = {
            key: int(n)
            for key, n in session.execute(
                select(inner.c.category, func.count()).group_by(inner.c.category)
            ).all()
        }
        job = session.get(ProcessingJob, job_id)
        if job is not None:
            job.summary = {**(job.summary or {}), "categories": counts}


def _save(session: Session, owner_id: uuid.UUID, keys: list[str], categories: list[str]) -> None:
    for start in range(0, len(keys), _KEY_CHUNK):
        chunk = keys[start : start + _KEY_CHUNK]
        stmt = insert(CategoryOverride).values(
            [
                {"id": uuid.uuid4(), "owner_id": owner_id, "profile_key": k, "categories": categories}
                for k in chunk
            ]
        )
        session.execute(
            stmt.on_conflict_do_update(
                constraint="uq_category_overrides_owner_key",
                set_={"categories": stmt.excluded.categories, "updated_at": func.now()},
            )
        )


def _set_rows(
    session: Session, owner_id: uuid.UUID, keys: list[str], row_ids: list[uuid.UUID], categories: list[str]
) -> set[uuid.UUID]:
    """Set the categories of every connection of these people (all jobs) and of these rows. Returns job ids."""
    jobs: set[uuid.UUID] = set()
    targets = [Connection.profile_key.in_(keys[i : i + _KEY_CHUNK]) for i in range(0, len(keys), _KEY_CHUNK)]
    targets += [Connection.id.in_(row_ids[i : i + _KEY_CHUNK]) for i in range(0, len(row_ids), _KEY_CHUNK)]
    for target in targets:
        result = session.execute(
            update(Connection)
            .where(Connection.owner_id == owner_id, target)
            .values(categories=categories, categories_overridden=True)
            .returning(Connection.job_id)
        )
        jobs.update(r[0] for r in result)
    return jobs


def set_categories(session: Session, owner_id: uuid.UUID, connection: Connection, fix: CategoryFix) -> None:
    keys = [connection.profile_key] if connection.profile_key else []
    rows = [] if connection.profile_key else [connection.id]
    _save(session, owner_id, keys, fix.categories)
    recount(session, _set_rows(session, owner_id, keys, rows, fix.categories))
    session.refresh(connection)


def reset_categories(session: Session, owner_id: uuid.UUID, connection: Connection) -> None:
    """Undo a fix: back to what the rules said, in every job where the person appears."""
    target = (
        Connection.profile_key == connection.profile_key
        if connection.profile_key
        else Connection.id == connection.id
    )
    if connection.profile_key:
        session.execute(
            delete(CategoryOverride).where(
                CategoryOverride.owner_id == owner_id, CategoryOverride.profile_key == connection.profile_key
            )
        )
    result = session.execute(
        update(Connection)
        .where(Connection.owner_id == owner_id, target)
        .values(categories=Connection.auto_categories, categories_overridden=False)
        .returning(Connection.job_id)
    )
    recount(session, {r[0] for r in result})
    session.refresh(connection)


def fix_by_title(session: Session, owner_id: uuid.UUID, job_id: uuid.UUID, fix: TitleFix) -> int:
    """Apply one fix to every connection in this job with exactly this title (case and spacing ignored)."""
    matches = session.execute(
        select(Connection.id, Connection.profile_key).where(
            Connection.owner_id == owner_id,
            Connection.job_id == job_id,
            _title_column() == _normalized_title(fix.title),
        )
    ).all()
    if not matches:
        return 0
    keys = sorted({m.profile_key for m in matches if m.profile_key})
    rows = [m.id for m in matches if not m.profile_key]
    _save(session, owner_id, keys, fix.categories)
    recount(session, _set_rows(session, owner_id, keys, rows, fix.categories))
    return len(matches)


def apply_saved(session: Session, owner_id: uuid.UUID, rows: list[dict[str, Any]]) -> int:
    """Before a job's results are written: give each known person their saved categories. Returns how many."""
    keys = [r["profile_key"] for r in rows if r.get("profile_key")]
    saved: dict[str, list[str]] = {}
    for start in range(0, len(keys), _KEY_CHUNK):
        chunk = keys[start : start + _KEY_CHUNK]
        found = session.execute(
            select(CategoryOverride.profile_key, CategoryOverride.categories).where(
                CategoryOverride.owner_id == owner_id, CategoryOverride.profile_key.in_(chunk)
            )
        )
        saved.update({key: list(categories) for key, categories in found})
    applied = 0
    for row in rows:
        categories = saved.get(row.get("profile_key") or "")
        if categories is not None:
            row["categories"] = list(categories)
            row["categories_overridden"] = True
            applied += 1
    return applied

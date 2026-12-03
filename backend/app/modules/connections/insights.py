"""Read-only views over one job's results: unrecognised titles, changes since another upload, companies, and the
numbers behind the charts. Every query is scoped to the owner and the job."""

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from sqlalchemy import Select, and_, exists, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session, aliased
from sqlalchemy.types import Text

from app.core.errors import UnprocessableError
from app.core.pagination import PageParams, count
from app.modules.connections.filters import escape_like
from app.modules.connections.models import Connection
from app.modules.connections.rules import SENIORITY_KEYS
from app.modules.jobs.models import ProcessingJob
from app.modules.uploads.models import Upload

ChangeKind = Literal["added", "removed"]
CompanySort = Literal["size", "name"]


# --- Unrecognised titles ------------------------------------------------------------------------------------


@dataclass
class TitleCount:
    title: str
    count: int
    fixed: int  # how many of them the user has already given categories


@dataclass
class UnmatchedTitles:
    connections: int
    titles: int
    items: list[TitleCount] = field(default_factory=list)


def unmatched_titles(session: Session, owner_id: uuid.UUID, job_id: uuid.UUID, limit: int) -> UnmatchedTitles:
    """The titles the rules put in Other, most common first, grouped case- and spacing-insensitively."""
    key = func.lower(func.regexp_replace(func.btrim(Connection.position), r"\s+", " ", "g"))
    where = and_(
        Connection.owner_id == owner_id,
        Connection.job_id == job_id,
        Connection.auto_categories == literal(["other"], ARRAY(Text)),
    )
    grouped = (
        select(
            key.label("key"),
            func.mode().within_group(Connection.position.asc()).label("title"),
            func.count().label("n"),
            func.count().filter(Connection.categories_overridden).label("fixed"),
        )
        .where(where)
        .group_by(key)
    )
    total_rows = int(session.scalar(select(func.count()).select_from(Connection).where(where)) or 0)
    total_titles = count(session, grouped)
    sub = grouped.subquery()
    items = [
        TitleCount(r.title, int(r.n), int(r.fixed))
        for r in session.execute(select(sub).order_by(sub.c.n.desc(), sub.c.key).limit(limit))
    ]
    return UnmatchedTitles(total_rows, total_titles, items)


# --- Changes between two uploads ------------------------------------------------------------------------------


def comparison_base(
    session: Session, owner_id: uuid.UUID, job: ProcessingJob, against: uuid.UUID | None
) -> ProcessingJob | None:
    """The job to compare with: the one asked for, or the newest completed upload made before this one."""
    if against is not None:
        if against == job.id:
            raise UnprocessableError("changes.same_job", "Choose a different file to compare with.")
        base = session.scalars(
            select(ProcessingJob).where(ProcessingJob.owner_id == owner_id, ProcessingJob.id == against)
        ).first()
        if base is None or base.status != "completed":
            raise UnprocessableError(
                "changes.base_unavailable",
                "That file isn't available to compare with. Choose a processed file.",
            )
        return base
    this_upload = session.get(Upload, job.upload_id)
    if this_upload is None:
        return None
    return session.scalars(
        select(ProcessingJob)
        .join(Upload, Upload.id == ProcessingJob.upload_id)
        .where(
            ProcessingJob.owner_id == owner_id,
            ProcessingJob.status == "completed",
            ProcessingJob.id != job.id,
            Upload.created_at < this_upload.created_at,
        )
        .order_by(Upload.created_at.desc(), ProcessingJob.id.desc())
        .limit(1)
    ).first()


def _only_in(owner_id: uuid.UUID, job_id: uuid.UUID, other_job_id: uuid.UUID) -> Select[Any]:
    """Connections of `job_id` whose person (profile URL) isn't in `other_job_id`."""
    other = aliased(Connection)
    return select(Connection).where(
        Connection.owner_id == owner_id,
        Connection.job_id == job_id,
        Connection.profile_key.is_not(None),
        ~exists().where(other.job_id == other_job_id, other.profile_key == Connection.profile_key),
    )


@dataclass
class ChangeCounts:
    added: int
    removed: int
    in_both: int
    without_url: int  # rows of either file that have no profile URL and so can't be matched


def change_counts(
    session: Session, owner_id: uuid.UUID, job_id: uuid.UUID, base_id: uuid.UUID
) -> ChangeCounts:
    added = count(session, _only_in(owner_id, job_id, base_id))
    removed = count(session, _only_in(owner_id, base_id, job_id))
    with_url = int(
        session.scalar(
            select(func.count()).where(
                Connection.owner_id == owner_id,
                Connection.job_id == job_id,
                Connection.profile_key.is_not(None),
            )
        )
        or 0
    )
    without_url = int(
        session.scalar(
            select(func.count()).where(
                Connection.owner_id == owner_id,
                Connection.job_id.in_([job_id, base_id]),
                Connection.profile_key.is_(None),
            )
        )
        or 0
    )
    return ChangeCounts(added, removed, with_url - added, without_url)


def change_page(
    session: Session,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    base_id: uuid.UUID,
    kind: ChangeKind,
    params: PageParams,
) -> tuple[list[Connection], int]:
    stmt = _only_in(owner_id, job_id, base_id) if kind == "added" else _only_in(owner_id, base_id, job_id)
    total = count(session, stmt)
    order = [Connection.connected_on.desc().nulls_last(), Connection.row_number, Connection.id]
    rows = session.scalars(stmt.order_by(*order).limit(params.page_size).offset(params.offset))
    return list(rows), total


# --- Companies --------------------------------------------------------------------------------------------------


@dataclass
class CompanyRow:
    key: str
    name: str
    count: int
    categories: dict[str, int]
    seniority: dict[str, int]


def companies(
    session: Session,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    categories: list[str],
    q: str | None,
    sort: CompanySort,
    params: PageParams,
) -> tuple[list[CompanyRow], int]:
    """Connections grouped by company (normalize.company_key: case, punctuation and legal suffixes ignored).

    With categories chosen, only those connections count."""
    key = Connection.company_key
    where = [
        Connection.owner_id == owner_id,
        Connection.job_id == job_id,
        Connection.company_key.is_not(None),
    ]
    if categories:
        where.append(Connection.categories.overlap(categories))
    if q:
        where.append(func.lower(Connection.company).like(f"%{escape_like(q.lower())}%", escape="\\"))
    grouped = (
        select(
            key.label("key"),
            func.mode().within_group(Connection.company.asc()).label("name"),
            func.count().label("n"),
        )
        .where(*where)
        .group_by(key)
    )
    total = count(session, grouped)
    sub = grouped.subquery()
    order = [sub.c.n.desc(), sub.c.key] if sort == "size" else [sub.c.key]
    page = session.execute(select(sub).order_by(*order).limit(params.page_size).offset(params.offset)).all()
    if not page:
        return [], total

    keys = [r.key for r in page]
    by_category: dict[str, dict[str, int]] = {k: {} for k in keys}
    category = func.unnest(Connection.categories).label("category")
    inner = select(key.label("key"), category).where(*where, key.in_(keys)).subquery()
    for r in session.execute(
        select(inner.c.key, inner.c.category, func.count()).group_by(inner.c.key, inner.c.category)
    ):
        by_category[str(r[0])][r[1]] = int(r[2])
    by_level: dict[str, dict[str, int]] = {k: {} for k in keys}
    for r in session.execute(
        select(key, Connection.seniority, func.count())
        .where(*where, key.in_(keys))
        .group_by(key, Connection.seniority)
    ):
        by_level[str(r[0])][r[1]] = int(r[2])
    return [
        CompanyRow(str(r.key), r.name, int(r.n), by_category[r.key], by_level[r.key]) for r in page
    ], total


# --- Chart numbers ------------------------------------------------------------------------------------------------


@dataclass
class Stats:
    by_month: list[tuple[str, int]]  # every month from the first to the last connection, including empty ones
    by_seniority: dict[str, int]
    with_date: int
    without_date: int


def _months(first: date, last: date) -> list[str]:
    out: list[str] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        out.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def stats(session: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> Stats:
    scope = (Connection.owner_id == owner_id, Connection.job_id == job_id)
    month = func.to_char(func.date_trunc("month", Connection.connected_on), "YYYY-MM")
    counted = {
        m: int(n)
        for m, n in session.execute(
            select(month, func.count()).where(*scope, Connection.connected_on.is_not(None)).group_by(month)
        )
    }
    by_month: list[tuple[str, int]] = []
    if counted:
        first = date.fromisoformat(min(counted) + "-01")
        last = date.fromisoformat(max(counted) + "-01")
        by_month = [(m, counted.get(m, 0)) for m in _months(first, last)]
    levels = {
        level: int(n)
        for level, n in session.execute(
            select(Connection.seniority, func.count()).where(*scope).group_by(Connection.seniority)
        )
    }
    without = int(session.scalar(select(func.count()).where(*scope, Connection.connected_on.is_(None))) or 0)
    return Stats(
        by_month=by_month,
        by_seniority={k: levels.get(k, 0) for k in SENIORITY_KEYS},
        with_date=sum(counted.values()),
        without_date=without,
    )

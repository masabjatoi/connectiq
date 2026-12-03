"""Phase 2 routes on a completed job: category fixes, unrecognised titles, changes, companies and chart numbers."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.core.pagination import Page, PageParams, page_params
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.connections import insights, overrides
from app.modules.connections.models import Connection
from app.modules.connections.rules import CATEGORY_KEYS, SENIORITY_LABELS
from app.modules.connections.schemas import (
    ChangesOut,
    CompanyOut,
    ComparedFileOut,
    ConnectionOut,
    LevelCount,
    MonthCount,
    StatsOut,
    TitleCountOut,
    TitleFixOut,
    UnmatchedTitlesOut,
)
from app.modules.jobs.router import completed_job
from app.modules.uploads.models import Upload

router = APIRouter(prefix="/api/v1/jobs/{job_id}", tags=["insights"])


def _connection(db: Session, user: User, job_id: uuid.UUID, connection_id: uuid.UUID) -> Connection:
    found = db.scalars(
        select(Connection).where(
            Connection.owner_id == user.id, Connection.job_id == job_id, Connection.id == connection_id
        )
    ).first()
    if found is None:
        raise not_found()
    return found


@router.put("/connections/{connection_id}/categories", response_model=ConnectionOut)
def fix_categories(
    job_id: uuid.UUID,
    connection_id: uuid.UUID,
    body: overrides.CategoryFix,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ConnectionOut:
    """Replace one person's categories. The fix also applies to this person in other and future files."""
    job = completed_job(db, user, job_id)
    connection = _connection(db, user, job.id, connection_id)
    overrides.set_categories(db, user.id, connection, body)
    return ConnectionOut.model_validate(connection)


@router.delete("/connections/{connection_id}/categories", response_model=ConnectionOut)
def reset_categories(
    job_id: uuid.UUID,
    connection_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ConnectionOut:
    """Undo a fix: the person goes back to the categories the rules gave."""
    job = completed_job(db, user, job_id)
    connection = _connection(db, user, job.id, connection_id)
    overrides.reset_categories(db, user.id, connection)
    return ConnectionOut.model_validate(connection)


@router.post("/categories/by-title", response_model=TitleFixOut)
def fix_categories_by_title(
    job_id: uuid.UUID,
    body: overrides.TitleFix,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> TitleFixOut:
    """Give every connection in this file with exactly this title the same categories."""
    job = completed_job(db, user, job_id)
    return TitleFixOut(updated=overrides.fix_by_title(db, user.id, job.id, body))


@router.get("/unmatched-titles", response_model=UnmatchedTitlesOut)
def unmatched_titles(
    job_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> UnmatchedTitlesOut:
    job = completed_job(db, user, job_id)
    found = insights.unmatched_titles(db, user.id, job.id, limit)
    return UnmatchedTitlesOut(
        connections=found.connections,
        titles=found.titles,
        items=[TitleCountOut(title=t.title, count=t.count, fixed=t.fixed) for t in found.items],
    )


@router.get("/changes", response_model=ChangesOut)
def changes(
    job_id: uuid.UUID,
    against: uuid.UUID | None = Query(None, description="Job to compare with; default: the previous upload"),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ChangesOut:
    job = completed_job(db, user, job_id)
    base = insights.comparison_base(db, user.id, job, against)
    if base is None:
        return ChangesOut(base=None, added=0, removed=0, in_both=0, without_url=0)
    upload = db.get(Upload, base.upload_id)
    counts = insights.change_counts(db, user.id, job.id, base.id)
    return ChangesOut(
        base=ComparedFileOut(
            job_id=base.id,
            upload_id=base.upload_id,
            filename=upload.original_filename if upload else "",
            uploaded_at=upload.created_at if upload else base.created_at,
            connections=base.valid_rows,
        ),
        added=counts.added,
        removed=counts.removed,
        in_both=counts.in_both,
        without_url=counts.without_url,
    )


@router.get("/changes/{kind}", response_model=Page[ConnectionOut])
def change_list(
    job_id: uuid.UUID,
    kind: insights.ChangeKind,
    against: uuid.UUID | None = Query(None),
    params: PageParams = Depends(page_params(50)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[ConnectionOut]:
    """`added`: in this file, not in the other. `removed`: in the other file, not in this one."""
    job = completed_job(db, user, job_id)
    base = insights.comparison_base(db, user.id, job, against)
    if base is None:
        return Page[ConnectionOut](items=[], total=0, page=params.page, page_size=params.page_size)
    rows, total = insights.change_page(db, user.id, job.id, base.id, kind, params)
    return Page[ConnectionOut](
        items=[ConnectionOut.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/companies", response_model=Page[CompanyOut])
def companies(
    job_id: uuid.UUID,
    categories: list[str] = Query([], max_length=20),
    q: str | None = Query(None, max_length=100),
    sort: insights.CompanySort = Query("size"),
    params: PageParams = Depends(page_params(25)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[CompanyOut]:
    job = completed_job(db, user, job_id)
    chosen = [c for c in dict.fromkeys(categories) if c in CATEGORY_KEYS]
    text = " ".join(q.split()) if q else None
    rows, total = insights.companies(
        db, user.id, job.id, categories=chosen, q=text or None, sort=sort, params=params
    )
    return Page[CompanyOut](
        items=[
            CompanyOut(name=r.name, count=r.count, categories=r.categories, seniority=r.seniority)
            for r in rows
        ],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/stats", response_model=StatsOut)
def stats(
    job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> StatsOut:
    job = completed_job(db, user, job_id)
    found = insights.stats(db, user.id, job.id)
    return StatsOut(
        by_month=[MonthCount(month=m, count=n) for m, n in found.by_month],
        by_seniority=[
            LevelCount(key=k, label=SENIORITY_LABELS[k], count=n) for k, n in found.by_seniority.items()
        ],
        with_date=found.with_date,
        without_date=found.without_date,
    )

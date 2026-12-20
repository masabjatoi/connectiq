"""Activities, the work view, the activity log and the activity report (Phase 11)."""

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.core.pagination import PageParams, page_params
from app.db.session import get_session
from app.modules.activity import service
from app.modules.activity.models import KINDS, PRIORITIES, STATUSES, Activity
from app.modules.activity.schemas import (
    ActivityIn,
    ActivityOptions,
    ActivityOut,
    ActivityPage,
    ActivityUpdate,
    LogEntryOut,
    LogPage,
    Option,
    ReportOut,
    WorkOut,
)
from app.modules.activity.status import UNIFIED
from app.modules.auth.deps import current_user
from app.modules.auth.models import User

router = APIRouter(prefix="/api/v1", tags=["activity"])

Today = Query(..., alias="today", description="Your local date.")

SOURCE_LABELS = (
    ("activity", "Activities and notes"),
    ("message", "Emails and messages"),
    ("applied", "Applications"),
    ("found", "Opportunities found"),
    ("stage", "Interviews"),
    ("saved", "Saved posts and research"),
    ("history", "Contact history"),
)


def _out(db: Session, owner_id: uuid.UUID, items: list[Activity], today: date) -> list[ActivityOut]:
    n = service.names(
        db,
        owner_id,
        {a.contact_id for a in items},
        {a.company_id for a in items},
        {a.opportunity_id for a in items},
    )
    return [ActivityOut.build(a, today, n) for a in items]


@router.get("/activities/options", response_model=ActivityOptions)
def options(_: User = Depends(current_user)) -> ActivityOptions:
    return ActivityOptions(
        kinds=[Option(key=k, label=v) for k, v in KINDS],
        statuses=[Option(key=k, label=v) for k, v in STATUSES],
        unified_statuses=[Option(key=k, label=v) for k, v in UNIFIED],
        priorities=list(PRIORITIES),
        log_sources=[Option(key=k, label=v) for k, v in SOURCE_LABELS],
        periods=[Option(key=k, label=v) for k, v in service.PERIOD_LABELS.items()],
    )


@router.get("/activities", response_model=ActivityPage)
def list_activities(
    today: date = Today,
    kind: str | None = None,
    status_: str | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=200),
    contact_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    outreach_id: uuid.UUID | None = None,
    open_only: bool = False,
    since: date | None = None,
    until: date | None = None,
    page: PageParams = Depends(page_params(25)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ActivityPage:
    f = service.ActivityFilters(
        kind, status_, q, contact_id, company_id, opportunity_id, outreach_id, open_only, since, until
    )
    items, total = service.list_activities(db, user.id, f, today, page.offset, page.page_size)
    return ActivityPage(
        items=_out(db, user.id, items, today), total=total, page=page.page, page_size=page.page_size
    )


@router.post("/activities", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
def create(
    body: ActivityIn,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ActivityOut:
    a = service.save_activity(db, user.id, body.model_dump(exclude_unset=True) | {"kind": body.kind})
    return _out(db, user.id, [a], today)[0]


@router.get("/activities/{activity_id}", response_model=ActivityOut)
def get_one(
    activity_id: uuid.UUID,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ActivityOut:
    return _out(db, user.id, [service.get(db, user.id, activity_id)], today)[0]


@router.patch("/activities/{activity_id}", response_model=ActivityOut)
def update(
    activity_id: uuid.UUID,
    body: ActivityUpdate,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ActivityOut:
    values = body.model_dump(exclude_unset=True)
    for key in ("kind", "title", "priority"):
        if key in values and values[key] is None:
            del values[key]
    a = service.save_activity(db, user.id, values, activity_id)
    return _out(db, user.id, [a], today)[0]


@router.delete("/activities/{activity_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(
    activity_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    service.delete_activity(db, user.id, activity_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/work", response_model=WorkOut)
def work(
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> WorkOut:
    """What needs attention now, across activities, outreach and opportunities."""
    return WorkOut.build(today, service.work(db, user.id, today))


@router.get("/activity-log", response_model=LogPage)
def activity_log(
    today: date = Today,
    since: date | None = None,
    until: date | None = None,
    sources: str | None = Query(None, max_length=200, description="Comma-separated; all when empty."),
    contact_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=200),
    page: PageParams = Depends(page_params(50)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> LogPage:
    """Everything you did, newest first: activities, messages, applications, interviews, saved research."""
    until = until or today
    since = since or until - timedelta(days=29)
    chosen = tuple(s for s in (sources or "").split(",") if s)
    unknown = [s for s in chosen if s not in service.LOG_SOURCES]
    if unknown:
        raise UnprocessableError("activity.source", f"Unknown source: {unknown[0]}.")
    f = service.LogFilters(
        since=since,
        until=until,
        sources=chosen or service.LOG_SOURCES,
        contact_id=contact_id,
        company_id=company_id,
        opportunity_id=opportunity_id,
        q=q,
    )
    items, total = service.activity_log(db, user.id, today, f, page.offset, page.page_size)
    return LogPage(
        items=[LogEntryOut.build(e) for e in items],
        total=total,
        page=page.page,
        page_size=page.page_size,
        since=since,
        until=until,
    )


@router.get("/activity/report", response_model=ReportOut)
def activity_report(
    today: date = Today,
    period: str = Query("this_week"),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ReportOut:
    """Who you emailed or messaged, where you applied, where you're waiting, what's overdue, done and next."""
    return ReportOut.build(service.report(db, user.id, today, period))

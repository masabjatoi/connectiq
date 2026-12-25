"""Content Studio (Phase 12): LinkedIn posts, their calendar and history, and assistant suggestions."""

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.core.redis import get_redis
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.content import service
from app.modules.content.models import CATEGORIES, CATEGORY_KEYS, LINKEDIN_LIMIT, STATUS_KEYS, STATUSES
from app.modules.content.schemas import (
    CalendarOut,
    ContentOptions,
    DayOut,
    ImproveIn,
    ImproveOut,
    Option,
    OverviewOut,
    PostDetail,
    PostIn,
    PostOut,
    PostPage,
    PostUpdate,
    RevisionOut,
)
from app.modules.events.service import emit
from app.modules.linkedin import publishing

router = APIRouter(prefix="/api/v1", tags=["content"])

MAX_RANGE_DAYS = 62  # a month view with the days around it


def _today(today: date | None) -> date:
    return today or datetime.now(UTC).date()


def _detail(db: Session, owner_id: uuid.UUID, post_id: uuid.UUID, today: date) -> PostDetail:
    post = service.get(db, owner_id, post_id)
    return PostDetail(
        **PostOut.build(post, today).model_dump(),
        history=[RevisionOut.build(r) for r in service.history(db, owner_id, post.id)],
    )


@router.get("/content/options", response_model=ContentOptions)
def options(_: User = Depends(current_user)) -> ContentOptions:
    return ContentOptions(
        statuses=[Option(key=k, label=v) for k, v in STATUSES],
        categories=[Option(key=k, label=v) for k, v in CATEGORIES],
        limit=LINKEDIN_LIMIT,
    )


@router.get("/content/overview", response_model=OverviewOut)
def overview(
    today: date = Query(..., description="Your local date."),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OverviewOut:
    o = service.overview(db, user.id, today)
    return OverviewOut(
        next_post=PostOut.build(o.next_post, today) if o.next_post else None,
        overdue=[PostOut.build(p, today) for p in o.overdue],
        this_week=[PostOut.build(p, today) for p in o.this_week],
        week_start=o.week_start,
        week_end=o.week_end,
        published_this_month=o.published_this_month,
        in_review=o.in_review,
    )


@router.get("/content/calendar", response_model=CalendarOut)
def calendar(
    start: date,
    end: date,
    today: date = Query(..., description="Your local date."),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> CalendarOut:
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise UnprocessableError("content.range", f"Pick a range of up to {MAX_RANGE_DAYS} days.")
    posts = service.in_range(db, user.id, start, end)
    by_day: dict[date, list[PostOut]] = {}
    for p in posts:
        d = service.day_of(p)
        if d is not None:
            by_day.setdefault(d, []).append(PostOut.build(p, today))
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return CalendarOut(
        start=start,
        end=end,
        days=[DayOut(day=d, posts=by_day.get(d, [])) for d in days],
        unscheduled=[PostOut.build(p, today) for p in service.unscheduled(db, user.id)],
        counts=service.status_counts(posts),
    )


@router.get("/content/posts", response_model=PostPage)
def list_posts(
    today: date = Query(..., description="Your local date."),
    status_: list[str] = Query([], alias="status", max_length=10),
    category: list[str] = Query([], max_length=20),
    q: str | None = Query(None, max_length=200),
    since: date | None = None,
    until: date | None = None,
    open_only: bool = False,
    unscheduled: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PostPage:
    if any(s not in STATUS_KEYS for s in status_) or any(c not in CATEGORY_KEYS for c in category):
        raise UnprocessableError("content.filter", "Unknown status or category.")
    f = service.PostFilters(
        statuses=tuple(status_),
        categories=tuple(category),
        q=(q or "").strip() or None,
        since=since,
        until=until,
        open_only=open_only,
        unscheduled=unscheduled,
    )
    items, total = service.list_posts(db, user.id, f, page, page_size)
    return PostPage(
        items=[PostOut.build(p, today) for p in items], total=total, page=page, page_size=page_size
    )


@router.post("/content/posts", response_model=PostDetail, status_code=status.HTTP_201_CREATED)
def create(
    body: PostIn,
    today: date | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PostDetail:
    post = service.create(db, user.id, body.model_dump())
    return _detail(db, user.id, post.id, _today(today))


@router.get("/content/posts/{post_id}", response_model=PostDetail)
def get_one(
    post_id: uuid.UUID,
    today: date | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PostDetail:
    return _detail(db, user.id, post_id, _today(today))


@router.patch("/content/posts/{post_id}", response_model=PostDetail)
def update(
    post_id: uuid.UUID,
    body: PostUpdate,
    today: date | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PostDetail:
    changes = body.model_dump(exclude_unset=True, exclude={"source", "revision_note"})
    if "title" in changes and not changes["title"]:
        raise UnprocessableError("content.title", "A post needs a title or topic.")
    if "status" in changes and changes["status"] is None:
        raise UnprocessableError("content.status", "Pick a status.")
    service.update(db, user.id, post_id, changes, source=body.source, note=body.revision_note)
    publishing.follow_post(db, user.id, post_id)
    emit(db, user.id, "content.updated", {"post_id": str(post_id)})
    return _detail(db, user.id, post_id, _today(today))


@router.post("/content/posts/{post_id}/restore/{revision_id}", response_model=PostDetail)
def restore(
    post_id: uuid.UUID,
    revision_id: uuid.UUID,
    today: date | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PostDetail:
    service.restore(db, user.id, post_id, revision_id)
    publishing.follow_post(db, user.id, post_id)
    return _detail(db, user.id, post_id, _today(today))


@router.post("/content/posts/{post_id}/improve", response_model=ImproveOut)
def improve(
    post_id: uuid.UUID,
    body: ImproveIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ImproveOut:
    """A suggested rewrite. Nothing is saved; keep it with PATCH and source "assistant"."""
    s = service.improve(db, get_redis(), user.id, post_id, body.instruction)
    return ImproveOut(
        original=s.original,
        suggestion=s.suggestion,
        characters=len(s.suggestion),
        based_on_revision=s.based_on_revision,
    )


@router.delete("/content/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(
    post_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete(db, user.id, post_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

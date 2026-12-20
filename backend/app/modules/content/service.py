"""Content Studio: saving posts with their history, the calendar, the overview and assistant suggestions."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from redis import Redis
from sqlalchemy import Date, case, cast, func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import UnprocessableError, not_found
from app.modules.connections.filters import escape_like
from app.modules.content.models import (
    LINKEDIN_LIMIT,
    NEEDS_DATE,
    OPEN,
    STATUS_KEYS,
    STATUS_LABELS,
    ContentPost,
    ContentRevision,
)

UNSET: Any = object()


def _now() -> datetime:
    return datetime.now(UTC)


def week_of(d: date) -> tuple[date, date]:
    """Monday to Sunday of the week d is in."""
    start = d - timedelta(days=d.weekday())
    return start, start + timedelta(days=6)


def get(db: Session, owner_id: uuid.UUID, post_id: uuid.UUID) -> ContentPost:
    post = db.scalars(
        select(ContentPost).where(ContentPost.id == post_id, ContentPost.owner_id == owner_id)
    ).first()
    if post is None:
        raise not_found()
    return post


def history(db: Session, owner_id: uuid.UUID, post_id: uuid.UUID) -> list[ContentRevision]:
    return list(
        db.scalars(
            select(ContentRevision)
            .where(ContentRevision.owner_id == owner_id, ContentRevision.post_id == post_id)
            .order_by(ContentRevision.number.desc())
        )
    )


def _revise(
    db: Session,
    post: ContentPost,
    kind: str,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    note: str | None = None,
) -> None:
    post.revision = (post.revision or 0) + 1 if kind != "created" else 1
    db.add(
        ContentRevision(
            owner_id=post.owner_id,
            post_id=post.id,
            number=post.revision,
            kind=kind,
            title=post.title,
            body=post.body,
            from_status=from_status,
            to_status=to_status,
            note=note,
            created_at=_now(),
        )
    )


def _check(post: ContentPost) -> None:
    if post.status in NEEDS_DATE and post.planned_for is None:
        raise UnprocessableError(
            "content.needs_date",
            f"A post that is {STATUS_LABELS[post.status].lower()} needs a day to post it on.",
        )
    if post.status == "published" and post.published_at is None:
        post.published_at = _now()  # you marked it published: it went out now unless you say when
    if post.status not in ("published", "archived"):
        post.published_at = None  # back in the works: it isn't out


def create(db: Session, owner_id: uuid.UUID, data: dict[str, Any]) -> ContentPost:
    post = ContentPost(owner_id=owner_id, **data)
    _check(post)
    db.add(post)
    db.flush()
    _revise(db, post, "created", to_status=post.status)
    db.flush()
    return post


def update(
    db: Session,
    owner_id: uuid.UUID,
    post_id: uuid.UUID,
    changes: dict[str, Any],
    *,
    source: str = "manual",
    note: str | None = None,
) -> ContentPost:
    """Apply the fields sent. A new title or text is a numbered revision; so is a status change."""
    post = get(db, owner_id, post_id)
    before = (post.title, post.body)
    old_status = post.status
    for key, value in changes.items():
        setattr(post, key, value)
    _check(post)
    if (post.title, post.body) != before:
        _revise(db, post, "assistant" if source == "assistant" else "edited", note=note)
    if post.status != old_status:
        _revise(db, post, "status", from_status=old_status, to_status=post.status, note=note)
    db.flush()
    return post


def restore(db: Session, owner_id: uuid.UUID, post_id: uuid.UUID, revision_id: uuid.UUID) -> ContentPost:
    """Bring back an earlier title and text as a new revision; nothing in between is lost."""
    post = get(db, owner_id, post_id)
    rev = db.scalars(
        select(ContentRevision).where(
            ContentRevision.id == revision_id,
            ContentRevision.post_id == post.id,
            ContentRevision.owner_id == owner_id,
        )
    ).first()
    if rev is None:
        raise not_found()
    if (post.title, post.body) == (rev.title, rev.body):
        return post
    post.title, post.body = rev.title, rev.body
    _revise(db, post, "restored", note=f"Restored version {rev.number}")
    db.flush()
    return post


def delete(db: Session, owner_id: uuid.UUID, post_id: uuid.UUID) -> None:
    db.delete(get(db, owner_id, post_id))
    db.flush()


# --- Lists, calendar, overview --------------------------------------------------------------------------------


def _day() -> Any:
    """The day a post belongs to on the calendar: when it went out, else the day it is planned for."""
    return case(
        (ContentPost.published_at.is_not(None), cast(ContentPost.published_at, Date)),
        else_=ContentPost.planned_for,
    )


@dataclass
class PostFilters:
    statuses: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    q: str | None = None
    since: date | None = None
    until: date | None = None
    open_only: bool = False
    unscheduled: bool = False


def _where(owner_id: uuid.UUID, f: PostFilters) -> list[Any]:
    w: list[Any] = [ContentPost.owner_id == owner_id]
    if f.statuses:
        w.append(ContentPost.status.in_(f.statuses))
    if f.open_only:
        w.append(ContentPost.status.in_(OPEN))
    if f.categories:
        w.append(ContentPost.category.in_(f.categories))
    if f.q:
        like = f"%{escape_like(f.q.lower())}%"
        w.append(
            or_(
                func.lower(ContentPost.title).like(like, escape="\\"),
                func.lower(func.coalesce(ContentPost.body, "")).like(like, escape="\\"),
                func.lower(func.coalesce(ContentPost.notes, "")).like(like, escape="\\"),
            )
        )
    if f.since:
        w.append(_day() >= f.since)
    if f.until:
        w.append(_day() <= f.until)
    if f.unscheduled:
        w.append(ContentPost.planned_for.is_(None))
        w.append(ContentPost.published_at.is_(None))
    return w


def list_posts(
    db: Session, owner_id: uuid.UUID, f: PostFilters, page: int, page_size: int
) -> tuple[list[ContentPost], int]:
    where = _where(owner_id, f)
    total = int(db.scalar(select(func.count()).select_from(ContentPost).where(*where)) or 0)
    rows = db.scalars(
        select(ContentPost)
        .where(*where)
        .order_by(_day().desc().nulls_first(), ContentPost.updated_at.desc(), ContentPost.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return list(rows), total


def in_range(db: Session, owner_id: uuid.UUID, start: date, end: date) -> list[ContentPost]:
    return list(
        db.scalars(
            select(ContentPost)
            .where(ContentPost.owner_id == owner_id, _day() >= start, _day() <= end)
            .order_by(_day(), ContentPost.created_at)
        )
    )


def day_of(p: ContentPost) -> date | None:
    return p.published_at.date() if p.published_at else p.planned_for


def unscheduled(db: Session, owner_id: uuid.UUID, limit: int = 50) -> list[ContentPost]:
    return list(
        db.scalars(
            select(ContentPost)
            .where(*_where(owner_id, PostFilters(open_only=True, unscheduled=True)))
            .order_by(ContentPost.updated_at.desc())
            .limit(limit)
        )
    )


def status_counts(posts: list[ContentPost]) -> dict[str, int]:
    counts = dict.fromkeys(STATUS_KEYS, 0)
    for p in posts:
        counts[p.status] += 1
    return counts


@dataclass
class Overview:
    next_post: ContentPost | None
    overdue: list[ContentPost]
    this_week: list[ContentPost]
    week_start: date
    week_end: date
    published_this_month: int
    in_review: int


def next_post(db: Session, owner_id: uuid.UUID, today: date) -> ContentPost | None:
    """The next post to go out: the earliest open post planned for today or later."""
    return db.scalars(
        select(ContentPost)
        .where(
            ContentPost.owner_id == owner_id,
            ContentPost.status.in_(OPEN),
            ContentPost.planned_for >= today,
        )
        .order_by(ContentPost.planned_for, ContentPost.created_at)
        .limit(1)
    ).first()


def overview(db: Session, owner_id: uuid.UUID, today: date) -> Overview:
    start, end = week_of(today)
    overdue = list(
        db.scalars(
            select(ContentPost)
            .where(
                ContentPost.owner_id == owner_id,
                ContentPost.status.in_(OPEN),
                ContentPost.planned_for < today,
            )
            .order_by(ContentPost.planned_for)
        )
    )
    month_start = today.replace(day=1)
    published = db.scalar(
        select(func.count())
        .select_from(ContentPost)
        .where(
            ContentPost.owner_id == owner_id,
            ContentPost.status.in_(("published", "archived")),
            ContentPost.published_at >= datetime.combine(month_start, time.min, tzinfo=UTC),
        )
    )
    in_review = db.scalar(
        select(func.count())
        .select_from(ContentPost)
        .where(ContentPost.owner_id == owner_id, ContentPost.status.in_(("ready_for_review", "approved")))
    )
    return Overview(
        next_post=next_post(db, owner_id, today),
        overdue=overdue,
        this_week=in_range(db, owner_id, start, end),
        week_start=start,
        week_end=end,
        published_this_month=int(published or 0),
        in_review=int(in_review or 0),
    )


# --- Assistant suggestions ------------------------------------------------------------------------------------

IMPROVE_PROMPT = """You edit LinkedIn posts for the author. Rewrite the post below as the author asked.

Rules:
- Keep the author's meaning, facts, names, numbers, links and first-person voice. Never add facts, results,
  numbers, quotes, names or claims that are not in the post.
- Keep it under {limit} characters. Plain text with line breaks; no markdown headings or bold markers.
- No hype words (game-changer, revolutionize, unlock, supercharge) and no emoji unless the post already uses them.
- Return ONE complete version of the whole post that replaces the original. Rewrite the original sentences
  themselves: never add new sentences in front and then repeat the original text, and never return only a part.
- Reply with the rewritten post only: no preface, no notes, no quotation marks around it.

The author asked for: {instruction}"""


@dataclass
class Suggestion:
    original: str
    suggestion: str
    based_on_revision: int
    notes: list[str] = field(default_factory=list)


def improve(
    db: Session, redis: Redis, owner_id: uuid.UUID, post_id: uuid.UUID, instruction: str | None
) -> Suggestion:
    """A rewrite suggestion from the assistant. Nothing is saved: you keep it or not."""
    from app.modules.assist import service as assist  # the provider, the usage record and the hourly limit

    post = get(db, owner_id, post_id)
    text = (post.body or "").strip()
    if not text:
        raise UnprocessableError("content.empty", "Write the post (or a rough version of it) first.")
    provider = assist._require_provider()
    s = get_settings()
    assist._limit(
        redis,
        f"assist:q:{assist._owner_key(owner_id)}",
        s.assist_questions_per_hour,
        3600,
        "assist.too_many_questions",
        "That's a lot of requests in one hour. Wait a little and try again.",
    )
    ask = (instruction or "").strip() or "make it clearer and easier to read, without changing what it says"
    messages = [
        {"role": "system", "content": IMPROVE_PROMPT.format(limit=LINKEDIN_LIMIT, instruction=ask)},
        {"role": "user", "content": f"Title (not posted): {post.title}\n\nPost:\n{text}"},
    ]
    reply = assist._complete(provider, owner_id, "content_improve", messages, [])
    suggestion = _clean_reply(reply.content or "")
    if not suggestion:
        raise UnprocessableError("content.no_suggestion", "The assistant didn't suggest anything. Try again.")
    return Suggestion(original=text, suggestion=suggestion, based_on_revision=post.revision)


def _clean_reply(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    for prefix in ("Here is the rewritten post:", "Here's the rewritten post:", "Rewritten post:"):
        if text.lower().startswith(prefix.lower()):
            text = text[len(prefix) :].strip()
    return text

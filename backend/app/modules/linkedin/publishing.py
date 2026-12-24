"""The publishing queue: approved posts go out on LinkedIn at the time you chose, exactly once.

The rules that keep a post from going out twice:
- At most one active publication per post (a partial unique index), so double clicks and races can't queue two.
- The worker claims due rows with FOR UPDATE SKIP LOCKED and commits the claim before calling LinkedIn, so two
  workers never send the same row, and a crash leaves a visible "publishing" row instead of a silent retry.
- Retries happen only when LinkedIn surely didn't take the post (429, connection refused). A timeout, a server
  error or a "publishing" row left behind by a dead worker becomes "needs_check": you look on LinkedIn and say
  whether it is there. Only a 201 with a post id marks a post published.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.logging import get_logger
from app.core.tasks import enqueue_after_commit
from app.db.session import new_session
from app.modules.content import service as content
from app.modules.content.models import ContentPost
from app.modules.events.service import emit
from app.modules.linkedin import client, service
from app.modules.linkedin.client import LinkedInError
from app.modules.linkedin.models import ACTIVE, LinkedInPublication, PublicationEvent

log = get_logger(__name__)
SWEEP_TASK = "linkedin.publish_due"
STALE_AFTER = timedelta(minutes=10)
CLAIM_LIMIT = 10
EARLIEST_PAST = timedelta(minutes=5)  # a time a little in the past means "now"
LATEST_FUTURE = timedelta(days=365)


def _now() -> datetime:
    return datetime.now(UTC)


def move(db: Session, p: LinkedInPublication, to: str, note: str | None = None) -> None:
    """Change status, record the step, and tell open pages."""
    db.add(
        PublicationEvent(
            owner_id=p.owner_id, publication_id=p.id, from_status=p.status, to_status=to, note=note
        )
    )
    p.status = to
    emit(
        db,
        p.owner_id,
        f"publication.{to}",
        {
            "publication_id": str(p.id),
            "post_id": str(p.post_id),
            "title": db.scalar(select(ContentPost.title).where(ContentPost.id == p.post_id)),
            "note": note,
        },
    )


def get(db: Session, owner_id: uuid.UUID, publication_id: uuid.UUID) -> LinkedInPublication:
    p = db.get(LinkedInPublication, publication_id)
    if p is None or p.owner_id != owner_id:
        raise NotFoundError("publication.not_found", "We couldn't find that publication.")
    return p


def for_post(db: Session, owner_id: uuid.UUID, post_id: uuid.UUID) -> list[LinkedInPublication]:
    return list(
        db.scalars(
            select(LinkedInPublication)
            .where(LinkedInPublication.owner_id == owner_id, LinkedInPublication.post_id == post_id)
            .order_by(LinkedInPublication.created_at.desc())
        )
    )


def history(db: Session, owner_id: uuid.UUID, publication_id: uuid.UUID) -> list[PublicationEvent]:
    get(db, owner_id, publication_id)
    return list(
        db.scalars(
            select(PublicationEvent)
            .where(PublicationEvent.publication_id == publication_id)
            .order_by(PublicationEvent.created_at, PublicationEvent.id)
        )
    )


def schedule(
    db: Session, owner_id: uuid.UUID, post_id: uuid.UUID, when: datetime | None
) -> LinkedInPublication:
    """Queue an approved post for `when` (None: now). The text is fixed at this moment."""
    post = content.get(db, owner_id, post_id)
    if post.status != "approved":
        raise UnprocessableError(
            "publication.not_approved", "Approve the post first: only approved posts are published."
        )
    text = (post.body or "").strip()
    if not text:
        raise UnprocessableError("publication.empty", "Write the post before scheduling it.")
    if len(text) > client.MAX_COMMENTARY:
        raise UnprocessableError(
            "publication.too_long",
            f"LinkedIn allows {client.MAX_COMMENTARY:,} characters; this post has {len(text):,}.",
        )
    now = _now()
    when = (when or now).astimezone(UTC)
    if when < now - EARLIEST_PAST:
        raise UnprocessableError("publication.in_past", "Choose a time that hasn't passed.")
    if when > now + LATEST_FUTURE:
        raise UnprocessableError("publication.too_far", "Schedule it within the next year.")
    account = service.require_publishing(db, owner_id)
    active = db.scalar(
        select(LinkedInPublication.id).where(
            LinkedInPublication.post_id == post_id, LinkedInPublication.status.in_(ACTIVE)
        )
    )
    if active is not None:
        raise ConflictError(
            "publication.already_queued",
            "This post is already scheduled or being published.",
            details={"publication_id": str(active)},
        )
    p = LinkedInPublication(
        owner_id=owner_id,
        post_id=post_id,
        account_id=account.id,
        status="scheduled",
        scheduled_for=when,
        next_attempt_at=when,
        commentary=text,
    )
    db.add(p)
    db.flush()
    db.add(PublicationEvent(owner_id=owner_id, publication_id=p.id, from_status=None, to_status="scheduled"))
    emit(db, owner_id, "publication.scheduled", {"publication_id": str(p.id), "post_id": str(post_id)})
    if when <= now + timedelta(seconds=60):
        enqueue_after_commit(db, SWEEP_TASK)
    db.flush()
    return p


def cancel(db: Session, owner_id: uuid.UUID, publication_id: uuid.UUID) -> LinkedInPublication:
    p = get(db, owner_id, publication_id)
    if p.status != "scheduled":
        raise ConflictError("publication.not_cancellable", "Only a scheduled post can be cancelled.")
    move(db, p, "cancelled", "Cancelled by you.")
    db.flush()
    return p


def retry(
    db: Session, owner_id: uuid.UUID, publication_id: uuid.UUID, when: datetime | None
) -> LinkedInPublication:
    """Try a failed publication again; for needs_check, only after you said it isn't on LinkedIn."""
    p = get(db, owner_id, publication_id)
    if p.status != "failed":
        raise ConflictError("publication.not_retryable", "Only a failed publication can be retried.")
    account = service.require_publishing(db, owner_id)
    now = _now()
    p.account_id = account.id
    p.scheduled_for = p.next_attempt_at = max((when or now).astimezone(UTC), now)
    p.attempts = 0
    p.error_code = p.error_message = None
    p.http_status = None
    move(db, p, "scheduled", "Retry requested by you.")
    if p.next_attempt_at <= now + timedelta(seconds=60):
        enqueue_after_commit(db, SWEEP_TASK)
    db.flush()
    return p


def resolve_check(
    db: Session, owner_id: uuid.UUID, publication_id: uuid.UUID, *, on_linkedin: bool, url: str | None
) -> LinkedInPublication:
    """You looked on LinkedIn. If the post is there, it is published; if not, it can be retried."""
    p = get(db, owner_id, publication_id)
    if p.status != "needs_check":
        raise ConflictError("publication.not_waiting", "This publication isn't waiting for a check.")
    if on_linkedin:
        _published(db, p, urn=None, url=url, note="You confirmed it is on LinkedIn.")
    else:
        p.error_code, p.error_message = "not_on_linkedin", "You checked: it isn't on LinkedIn."
        move(db, p, "failed", "You confirmed it isn't on LinkedIn; it can be retried.")
    db.flush()
    return p


def _published(db: Session, p: LinkedInPublication, *, urn: str | None, url: str | None, note: str) -> None:
    p.linkedin_urn = urn
    p.published_url = url or (client.post_url(urn) if urn else None)
    p.published_at = _now()
    p.error_code = p.error_message = None
    move(db, p, "published", note)
    post = content.get(db, p.owner_id, p.post_id)
    if post.status != "published":
        content.update(
            db,
            p.owner_id,
            p.post_id,
            {"status": "published", "published_at": p.published_at, "published_url": p.published_url},
            note="Published on LinkedIn through ConnectIQ" if urn else note,
        )


# --- the worker side ---------------------------------------------------------------------------------------------


def recover_stale(db: Session) -> int:
    """A row left in "publishing" by a worker that died: LinkedIn may have the post, so a person checks."""
    cutoff = _now() - STALE_AFTER
    rows = db.scalars(
        select(LinkedInPublication)
        .where(LinkedInPublication.status == "publishing", LinkedInPublication.started_at < cutoff)
        .with_for_update(skip_locked=True)
    ).all()
    for p in rows:
        p.error_code, p.error_message = (
            "interrupted",
            "Publishing was interrupted before LinkedIn confirmed it.",
        )
        move(db, p, "needs_check", "Interrupted; check LinkedIn before retrying.")
    return len(rows)


def claim_due(db: Session, limit: int = CLAIM_LIMIT) -> list[uuid.UUID]:
    rows = db.scalars(
        select(LinkedInPublication)
        .where(LinkedInPublication.status == "scheduled", LinkedInPublication.next_attempt_at <= _now())
        .order_by(LinkedInPublication.next_attempt_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    for p in rows:
        p.attempts += 1
        p.started_at = _now()
        move(db, p, "publishing", f"Attempt {p.attempts}.")
    return [p.id for p in rows]


def _backoff(attempts: int, retry_after: int | None) -> timedelta:
    return timedelta(seconds=retry_after if retry_after else min(60 * 2 ** (attempts - 1), 3600))


def _apply_error(db: Session, p: LinkedInPublication, exc: LinkedInError) -> None:
    p.error_code, p.error_message, p.http_status = exc.kind, exc.message, exc.status
    if exc.kind in ("rate_limited", "unreachable"):
        if p.attempts < get_settings().linkedin_publish_max_attempts:
            p.next_attempt_at = _now() + _backoff(p.attempts, exc.retry_after)
            move(
                db,
                p,
                "scheduled",
                f"LinkedIn didn't take it ({exc.kind}); trying again at {p.next_attempt_at:%H:%M} UTC.",
            )
        else:
            move(db, p, "failed", f"Gave up after {p.attempts} attempts: {exc.message}")
    elif exc.kind == "ambiguous":
        move(db, p, "needs_check", f"{exc.message} Check LinkedIn before retrying.")
    elif exc.kind == "auth":
        move(db, p, "failed", "The LinkedIn connection expired. Reconnect, then retry.")
    elif exc.kind == "permission":
        move(db, p, "failed", f"LinkedIn refused: {exc.message}")
    else:
        move(db, p, "failed", exc.message)


def publish_one(publication_id: uuid.UUID) -> str:
    """Send one claimed publication. Runs in its own transaction."""
    db = new_session()
    try:
        p = db.get(LinkedInPublication, publication_id, with_for_update=True)
        if p is None or p.status != "publishing":
            return "skipped"
        account = service.get_account(db, p.owner_id)
        if account is None or account.id != p.account_id:
            p.error_code, p.error_message = "disconnected", "No LinkedIn account is connected."
            move(db, p, "failed", "Connect LinkedIn, then retry.")
            db.commit()
            return "failed"
        try:
            token = service.access_token(db, account)
            urn = client.create_post(token, account.member_id, p.commentary, p.visibility)
        except LinkedInError as exc:
            if exc.kind == "auth":
                service.mark_expired(db, account, exc.message)
            _apply_error(db, p, exc)
            log.warning("linkedin.publish_error", kind=exc.kind, status=exc.status)
            db.commit()
            return p.status
        _published(db, p, urn=urn, url=None, note="Published on LinkedIn.")
        db.commit()
        log.info("linkedin.published")
        return "published"
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def sweep() -> dict[str, int]:
    """One pass of the queue: recover interrupted rows, claim what's due, publish each."""
    db = new_session()
    try:
        stale = recover_stale(db)
        ids = claim_due(db)
        db.commit()
    finally:
        db.close()
    results: dict[str, int] = {"interrupted": stale}
    for pid in ids:
        outcome = publish_one(pid)
        results[outcome] = results.get(outcome, 0) + 1
    return results


def follow_post(db: Session, owner_id: uuid.UUID, post_id: uuid.UUID) -> None:
    """Keep a scheduled publication in step with its post after an edit.

    New text while it's still approved replaces the queued text; a post moved out of "approved" (back to draft,
    archived, marked published by hand) cancels what was scheduled, so nothing unapproved goes out.
    """
    p = db.scalars(
        select(LinkedInPublication).where(
            LinkedInPublication.post_id == post_id, LinkedInPublication.status == "scheduled"
        )
    ).first()
    if p is None:
        return
    post = content.get(db, owner_id, post_id)
    text = (post.body or "").strip()
    if post.status != "approved":
        move(db, p, "cancelled", "Cancelled: the post is no longer approved.")
    elif not text or len(text) > client.MAX_COMMENTARY:
        move(db, p, "cancelled", "Cancelled: the post's text can't be published as it is now.")
    elif text != p.commentary:
        p.commentary = text
        db.add(
            PublicationEvent(
                owner_id=owner_id,
                publication_id=p.id,
                from_status="scheduled",
                to_status="scheduled",
                note="The queued text was updated to the post's new text.",
            )
        )
    db.flush()

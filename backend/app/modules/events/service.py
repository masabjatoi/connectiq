"""Record events with the change that caused them, and read them back in order."""

import uuid
from typing import Any

from sqlalchemy import delete, event, func, select
from sqlalchemy.orm import Session

from app.modules.events.models import KINDS, AppEvent

KEEP_DAYS = 30
_WAITING = "app_events"
_LOCK = 814_014


def emit(db: Session, owner_id: uuid.UUID, kind: str, payload: dict[str, Any] | None = None) -> None:
    """Record an event with the caller's change: it is saved only if the change itself commits."""
    assert kind in KINDS, kind
    if not db.in_transaction():
        db.begin()  # so a rollback is noticed and drops the event too
    db.info.setdefault(_WAITING, []).append(AppEvent(owner_id=owner_id, kind=kind, payload=payload or {}))


@event.listens_for(Session, "before_commit")
def _write(db: Session) -> None:
    """Number the events at the very end, one commit at a time per person.

    Readers ask for "everything after N". If a slow transaction took number 5 early and a quick one committed 6
    first, a reader at 6 would never see 5. Taking the numbers under a lock that lasts only for the commit keeps
    number order and commit order the same, without holding anyone up during the work itself.
    """
    if db.in_nested_transaction() or not db.info.get(_WAITING):
        return
    db.flush()  # the change itself first, so nothing waits for a row while holding the lock
    waiting: list[AppEvent] = db.info.pop(_WAITING)
    for owner in sorted({str(e.owner_id) for e in waiting}):
        db.execute(select(func.pg_advisory_xact_lock(_LOCK, func.hashtext(owner))))
    for e in waiting:
        db.add(e)
        db.flush()


@event.listens_for(Session, "after_rollback")
def _forget(db: Session) -> None:
    if not db.in_nested_transaction():
        db.info.pop(_WAITING, None)


def latest_id(db: Session, owner_id: uuid.UUID) -> int:
    return (
        db.scalar(select(func.coalesce(func.max(AppEvent.id), 0)).where(AppEvent.owner_id == owner_id)) or 0
    )


def after(db: Session, owner_id: uuid.UUID, last_id: int, limit: int = 100) -> list[AppEvent]:
    return list(
        db.scalars(
            select(AppEvent)
            .where(AppEvent.owner_id == owner_id, AppEvent.id > last_id)
            .order_by(AppEvent.id)
            .limit(limit)
        )
    )


def prune(db: Session) -> int:
    """Old events are only history; pages that were away longer than this reload instead of catching up."""
    result = db.execute(
        delete(AppEvent).where(AppEvent.created_at < func.now() - func.make_interval(0, 0, 0, KEEP_DAYS))
    )
    return int(getattr(result, "rowcount", 0) or 0)


def as_dict(e: AppEvent) -> dict[str, Any]:
    return {"id": e.id, "kind": e.kind, "payload": e.payload, "at": e.created_at.isoformat()}

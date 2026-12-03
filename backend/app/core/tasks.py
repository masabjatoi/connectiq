"""Send Celery tasks only after the database transaction that makes them valid has committed."""

from collections.abc import Callable
from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.logging import get_logger

log = get_logger(__name__)

# Tests replace this to capture (or run) tasks instead of sending them to the broker.
_sender: Callable[[str, tuple[Any, ...]], None] | None = None


def set_sender_for_tests(fn: Callable[[str, tuple[Any, ...]], None] | None) -> None:
    global _sender
    _sender = fn


def send_task(name: str, args: tuple[Any, ...] = ()) -> None:
    """Send now. A broker outage is logged, not raised: the job stays `queued` and can be retried."""
    try:
        if _sender is not None:
            _sender(name, args)
            return
        from app.worker import celery_app

        celery_app.send_task(name, args=list(args))
    except Exception as exc:  # noqa: BLE001
        log.warning("task.enqueue_failed", task=name, error_type=type(exc).__name__)


def enqueue_after_commit(session: Session, name: str, args: tuple[Any, ...] = ()) -> None:
    event.listen(session, "after_commit", lambda _: send_task(name, args), once=True)

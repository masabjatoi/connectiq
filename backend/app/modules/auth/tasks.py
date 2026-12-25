"""Celery entry points: send a one-time link, delete an account, and the hourly sweep."""

import uuid
from typing import Any

from sqlalchemy.exc import OperationalError

from app.core.email import EmailError
from app.core.logging import get_logger
from app.modules.auth import deletion, links
from app.worker import celery_app

log = get_logger(__name__)


@celery_app.task(bind=True, name=links.SEND_TASK, max_retries=5)
def send_link(self: Any, user_id: str, purpose: links.Purpose) -> str:
    try:
        return "sent" if links.send(uuid.UUID(user_id), purpose) else "nobody"
    except EmailError as exc:
        if exc.temporary and self.request.retries < self.max_retries:
            log.warning("auth.link_retry", purpose=purpose, reason=exc.reason)
            raise self.retry(countdown=min(15 * 2**self.request.retries, 300)) from None
        log.error("auth.link_not_sent", purpose=purpose, reason=exc.reason)
        return "failed"
    except OperationalError as exc:
        raise self.retry(countdown=10, exc=RuntimeError(type(exc).__name__)) from None


@celery_app.task(bind=True, name=deletion.TASK, max_retries=5)
def delete_account(self: Any, user_id: str) -> str:
    try:
        return "deleted" if deletion.run(uuid.UUID(user_id)) else "nothing"
    except OperationalError as exc:  # a lock conflict with work in progress, or a database restart
        log.warning("account.delete_retry", error_type=type(exc).__name__)
        raise self.retry(countdown=30, exc=RuntimeError(type(exc).__name__)) from None


@celery_app.task(name="auth.sweep")
def sweep() -> int:
    return deletion.sweep()

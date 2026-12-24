"""Celery entry points: the publishing sweep (every minute) and the daily connection check."""

from typing import Any

from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.logging import get_logger
from app.db.session import new_session
from app.modules.events import service as events
from app.modules.linkedin import publishing, service
from app.modules.linkedin.models import LinkedInAccount
from app.worker import celery_app

log = get_logger(__name__)


@celery_app.task(bind=True, name=publishing.SWEEP_TASK, max_retries=3)
def publish_due(self: Any) -> dict[str, int]:
    try:
        results = publishing.sweep()
    except (OperationalError, RedisConnectionError, ConnectionError) as exc:
        log.warning("linkedin.sweep_transient", error_type=type(exc).__name__)
        raise self.retry(countdown=30) from None
    if any(v for k, v in results.items()):
        log.info("linkedin.sweep", **results)
    return results


@celery_app.task(name="linkedin.check_accounts")
def check_accounts() -> int:
    """Once a day, ask LinkedIn whether each connected token still works (read-only)."""
    db = new_session()
    try:
        accounts = db.scalars(select(LinkedInAccount).where(LinkedInAccount.status == "connected")).all()
        for account in accounts:
            service.check(db, account)
            db.commit()
        return len(accounts)
    finally:
        db.close()


@celery_app.task(name="events.prune")
def prune_events() -> int:
    db = new_session()
    try:
        removed = events.prune(db)
        db.commit()
        return removed
    finally:
        db.close()

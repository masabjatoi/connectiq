"""Celery entry point for re-classifying a user's results after their rules change."""

import uuid
from typing import Any

from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.core.logging import get_logger
from app.modules.rules import reclassify
from app.worker import celery_app

log = get_logger(__name__)
BUSY_RETRY_SECONDS = 3


@celery_app.task(bind=True, name="rules.reclassify", max_retries=40)
def reclassify_owner(self: Any, owner_id: str) -> str:
    try:
        changed = reclassify.run(uuid.UUID(owner_id))
    except (OperationalError, RedisConnectionError, ConnectionError, TimeoutError) as exc:
        log.warning("rules.reclassify_transient", error_type=type(exc).__name__)
        raise self.retry(countdown=min(2 ** (self.request.retries + 1), 60)) from None
    if changed is None:  # another run for this user holds the lock; this one must still run after it
        raise self.retry(countdown=BUSY_RETRY_SECONDS)
    return "done"

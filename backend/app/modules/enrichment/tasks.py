"""Celery entry point for company research: one batch per task, then the next batch is queued."""

import uuid
from typing import Any

from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.core.logging import get_logger
from app.core.tasks import send_task
from app.modules.enrichment import profiles, service
from app.worker import celery_app

log = get_logger(__name__)


@celery_app.task(bind=True, name=service.TASK, max_retries=8)
def research_companies(self: Any, run_id: str) -> str:
    try:
        more = service.process_batch(uuid.UUID(run_id))
    except service.RateLimitedError as wait:
        research_companies.apply_async((run_id,), countdown=wait.seconds)
        return "waiting"
    except (OperationalError, RedisConnectionError, ConnectionError, TimeoutError) as exc:
        log.warning("enrichment.transient", error_type=type(exc).__name__)
        raise self.retry(countdown=min(2 ** (self.request.retries + 1), 60)) from None
    except Exception as exc:  # noqa: BLE001 - fail the run with a fixed message, never provider output
        log.error("enrichment.unexpected", error_type=type(exc).__name__)
        service._finish(
            uuid.UUID(run_id), "failed", "enrichment.error", "Research stopped on an unexpected error."
        )
        return "failed"
    if more:
        send_task(service.TASK, (run_id,))
    return "more" if more else "done"


@celery_app.task(bind=True, name=profiles.TASK, max_retries=8)
def lookup_profiles(self: Any, run_id: str) -> str:
    """One step of a profile lookup; queues the next step after the wait the step asks for."""
    try:
        wait = profiles.step(uuid.UUID(run_id))
    except (OperationalError, RedisConnectionError, ConnectionError, TimeoutError) as exc:
        log.warning("profiles.transient", error_type=type(exc).__name__)
        raise self.retry(countdown=min(2 ** (self.request.retries + 1), 60)) from None
    except Exception as exc:  # noqa: BLE001 - fail the run with a fixed message, never provider output
        log.error("profiles.unexpected", error_type=type(exc).__name__)
        profiles._finish(
            uuid.UUID(run_id), "failed", "profiles.error", "The lookup stopped on an unexpected error."
        )
        return "failed"
    if wait is None:
        return "done"
    if wait <= 0:
        send_task(profiles.TASK, (run_id,))
    else:
        lookup_profiles.apply_async((run_id,), countdown=wait)
    return "more"

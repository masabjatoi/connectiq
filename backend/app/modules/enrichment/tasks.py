"""Celery entry points for background runs: one batch or step per task, then the next one is queued."""

import uuid
from types import ModuleType
from typing import Any

from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.core.logging import get_logger
from app.core.tasks import send_task
from app.modules.enrichment import profiles, saved_posts, service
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


def _next_step(task: Any, run_id: str, steps: ModuleType, what: str) -> str:
    """One step of a step-by-step run; queues the next step after the wait the step asks for."""
    try:
        wait = steps.step(uuid.UUID(run_id))
    except (OperationalError, RedisConnectionError, ConnectionError, TimeoutError) as exc:
        log.warning("enrichment.transient", run=what, error_type=type(exc).__name__)
        raise task.retry(countdown=min(2 ** (task.request.retries + 1), 60)) from None
    except Exception as exc:  # noqa: BLE001 - fail the run with a fixed message, never provider output
        log.error("enrichment.unexpected", run=what, error_type=type(exc).__name__)
        profiles._finish(
            uuid.UUID(run_id), "failed", f"{what}.error", "The lookup stopped on an unexpected error."
        )
        return "failed"
    if wait is None:
        return "done"
    if wait <= 0:
        send_task(steps.TASK, (run_id,))
    else:
        task.apply_async((run_id,), countdown=wait)
    return "more"


@celery_app.task(bind=True, name=profiles.TASK, max_retries=8)
def lookup_profiles(self: Any, run_id: str) -> str:
    return _next_step(self, run_id, profiles, "profiles")


@celery_app.task(bind=True, name=saved_posts.TASK, max_retries=8)
def collect_saved_posts(self: Any, run_id: str) -> str:
    return _next_step(self, run_id, saved_posts, "saved_posts")

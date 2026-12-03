"""The Celery entry point for processing a job."""

import uuid
from typing import Any

from celery.exceptions import SoftTimeLimitExceeded
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.core.logging import get_logger
from app.modules.jobs import pipeline
from app.worker import celery_app

log = get_logger(__name__)

# Errors that may clear up on their own: retried with backoff, the job put back in the queue first.
TRANSIENT = (OperationalError, RedisConnectionError, ConnectionError, TimeoutError)


def retry_delay(retries: int) -> int:
    return int(min(2 ** (retries + 1), get_settings().task_retry_backoff_max_seconds))


def execute(job_id: uuid.UUID, retries: int, max_retries: int) -> tuple[str, int | None]:
    """Run the job and say what to do next: (outcome, retry delay in seconds or None).

    Separated from the Celery decorator so the retry behaviour can be tested without a broker.
    """
    try:
        return pipeline.run(job_id).value, None
    except TRANSIENT as exc:
        log.warning("job.transient_error", job_id=str(job_id), error_type=type(exc).__name__, retries=retries)
        try:
            pipeline.requeue(job_id)
        except Exception:  # noqa: BLE001 - the database may still be down; the stale check covers it
            log.warning("job.requeue_failed", job_id=str(job_id))
        if retries >= max_retries:
            try:
                pipeline.fail(job_id, *pipeline.UNAVAILABLE)
            except Exception:  # noqa: BLE001
                log.error("job.fail_unrecorded", job_id=str(job_id))
            return pipeline.Outcome.FAILED.value, None
        return "retry", retry_delay(retries)
    except SoftTimeLimitExceeded:
        pipeline.fail(job_id, "processing.timeout", "Processing took too long. Try a smaller file.")
        return pipeline.Outcome.FAILED.value, None
    except Exception as exc:  # noqa: BLE001 - anything unexpected fails the job with a safe message
        log.error("job.unexpected_error", job_id=str(job_id), error_type=type(exc).__name__)
        pipeline.fail(job_id, *pipeline.GENERIC_FAILURE)
        return pipeline.Outcome.FAILED.value, None


@celery_app.task(bind=True, name="jobs.process", max_retries=get_settings().task_max_retries)
def process_job(self: Any, job_id: str) -> str:
    outcome, delay = execute(uuid.UUID(job_id), self.request.retries, self.max_retries)
    if delay is not None:
        raise self.retry(countdown=delay)
    return outcome

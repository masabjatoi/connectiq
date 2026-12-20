"""Celery app. Tasks are idempotent, acknowledged late, and redelivered if a worker dies mid-task."""

from celery import Celery

from app.config import get_settings
from app.core.logging import configure_logging
from app.db import models  # noqa: F401  every table, so foreign keys resolve in the worker process

_settings = get_settings()
configure_logging()

celery_app = Celery("connectiq", broker=_settings.redis_url)
celery_app.conf.update(
    task_default_queue="default",
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    task_time_limit=_settings.task_time_limit_seconds,
    task_soft_time_limit=_settings.task_soft_time_limit_seconds,
    broker_connection_retry_on_startup=True,
    imports=("app.modules.jobs.tasks", "app.modules.rules.tasks", "app.modules.enrichment.tasks"),
)

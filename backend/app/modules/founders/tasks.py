"""Celery entry points: one short step per task, then the next one is queued."""

import uuid
from types import SimpleNamespace
from typing import Any

from app.modules.enrichment.tasks import next_step
from app.modules.founders import agent
from app.worker import celery_app


@celery_app.task(bind=True, name=agent.TASK, max_retries=8)
def research_founders(self: Any, run_id: str) -> str:
    result = next_step(self, run_id, agent, "founders")
    if result == "failed":
        agent.release(uuid.UUID(run_id))
    return result


@celery_app.task(bind=True, name=agent.FIND_TASK, max_retries=8)
def discover_founders(self: Any, run_id: str) -> str:
    return next_step(self, run_id, SimpleNamespace(TASK=agent.FIND_TASK, step=agent.find_step), "founders")

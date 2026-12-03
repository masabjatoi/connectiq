import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.modules.connections.filters import ConnectionFilters
from app.modules.jobs.models import ProcessingJob


class ProcessRequest(BaseModel):
    filters: ConnectionFilters = Field(default_factory=ConnectionFilters)


class CategoryCount(BaseModel):
    key: str
    label: str
    count: int


class JobOut(BaseModel):
    id: uuid.UUID
    upload_id: uuid.UUID
    status: str
    progress: int  # 0-100
    filters: dict[str, Any]
    attempts: int
    total_rows: int
    processed_rows: int
    valid_rows: int
    skipped_rows: int
    duplicate_rows: int
    warning_rows: int
    category_counts: list[CategoryCount]
    with_email: int
    missing_company: int
    missing_position: int
    rules_version: str | None
    # False while the results are being re-classified with the user's latest rules.
    rules_current: bool
    error_code: str | None
    error_message: str | None
    retryable: bool
    queued_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def build(
        cls, job: ProcessingJob, *, retryable: bool, categories: list[tuple[str, str]], rules_current: bool
    ) -> "JobOut":
        counts = (job.summary or {}).get("categories", {})
        if job.status == "completed":
            progress = 100
        elif job.total_rows:
            progress = min(99, int(job.processed_rows * 100 / job.total_rows))
        else:
            progress = 0
        return cls(
            id=job.id,
            upload_id=job.upload_id,
            status=job.status,
            progress=progress,
            filters=job.filters or {},
            attempts=job.attempts,
            total_rows=job.total_rows,
            processed_rows=job.processed_rows,
            valid_rows=job.valid_rows,
            skipped_rows=job.skipped_rows,
            duplicate_rows=job.duplicate_rows,
            warning_rows=job.warning_rows,
            category_counts=[
                CategoryCount(key=k, label=label, count=int(counts.get(k, 0))) for k, label in categories
            ],
            with_email=int((job.summary or {}).get("with_email", 0)),
            missing_company=int((job.summary or {}).get("missing_company", 0)),
            missing_position=int((job.summary or {}).get("missing_position", 0)),
            rules_version=job.rules_version,
            rules_current=rules_current,
            error_code=job.error_code,
            error_message=job.error_message,
            retryable=retryable,
            queued_at=job.queued_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )

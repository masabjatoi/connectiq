"""Start and retry processing jobs. No FastAPI imports."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.core.tasks import enqueue_after_commit
from app.modules.connections.filters import ConnectionFilters
from app.modules.jobs.models import ProcessingJob
from app.modules.jobs.pipeline import is_stale, now
from app.modules.jobs.repository import JobRepository
from app.modules.uploads.models import UploadContent
from app.modules.uploads.repository import UploadRepository

TASK = "jobs.process"


@dataclass(frozen=True)
class Started:
    job: ProcessingJob
    created: bool


def start(
    session: Session,
    uploads: UploadRepository,
    jobs: JobRepository,
    upload_id: uuid.UUID,
    filters: ConnectionFilters,
) -> Started:
    """Create the upload's job and queue it, or return the job it already has (no second job, ever)."""
    upload = uploads.get(upload_id, for_update=True)  # serializes concurrent "process" clicks
    existing = jobs.by_upload(upload.id)
    if existing is not None:
        return Started(existing, False)
    job = ProcessingJob(
        upload_id=upload.id,
        status="queued",
        filters=filters.model_dump(mode="json", exclude_defaults=True),
        total_rows=upload.data_rows,
        queued_at=now(),
    )
    jobs.add(job)
    try:
        with session.begin_nested():
            session.flush()
    except IntegrityError:  # another request created it in the meantime
        found = jobs.by_upload(upload.id)
        if found is None:
            raise
        return Started(found, False)
    enqueue_after_commit(session, TASK, (str(job.id),))
    return Started(job, True)


def retry(session: Session, jobs: JobRepository, job_id: uuid.UUID) -> ProcessingJob:
    """Retry a failed job, or one stuck in queued/processing past the stale limit."""
    job = jobs.get(job_id, for_update=True)
    if not (job.status == "failed" or is_stale(job)):
        raise ConflictError("jobs.not_retryable", "Only a failed or stuck job can be retried.")
    has_content = session.scalar(
        select(UploadContent.upload_id).where(UploadContent.upload_id == job.upload_id)
    )
    if has_content is None:
        raise ConflictError("jobs.file_gone", "The uploaded file is no longer available. Upload it again.")
    job.status = "queued"
    job.error_code = job.error_message = None
    job.queued_at = now()
    job.finished_at = None
    enqueue_after_commit(session, TASK, (str(job.id),))
    return job

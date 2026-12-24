"""The processing pipeline, run by the worker (and called directly by tests).

    claim (queued -> processing) -> read every row -> transform -> finish in ONE transaction:
    replace results, write counts, mark completed, delete the temporary file content.

Safe to run twice for the same job: a job that isn't claimable is left alone, and finishing replaces any
earlier results of the job instead of adding to them.
"""

import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging import get_logger
from app.db.session import unit_of_work
from app.modules.connections import normalize, overrides, transform
from app.modules.connections.models import Connection, RowIssue
from app.modules.connections.ruleset import Ruleset
from app.modules.contacts import sync as contacts_sync
from app.modules.events.service import emit
from app.modules.jobs.models import ProcessingJob
from app.modules.rules.service import load_ruleset
from app.modules.uploads import reader
from app.modules.uploads.models import Upload, UploadContent

log = get_logger(__name__)
INSERT_BATCH = 2000

GENERIC_FAILURE = (
    "processing.error",
    "Something went wrong while processing this file. Try again with Retry.",
)
UNAVAILABLE = ("processing.unavailable", "The service was temporarily unavailable. Try again with Retry.")
FILE_GONE = ("processing.file_missing", "The uploaded file is no longer available. Upload it again.")


class Outcome(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"  # not claimable: already done, running elsewhere, or deleted


def now() -> datetime:
    return datetime.now(UTC)


def is_stale(job: ProcessingJob, at: datetime | None = None) -> bool:
    """A job stuck in queued/processing for longer than JOB_STALE_SECONDS (a lost task or a crashed worker)."""
    at = at or now()
    since = job.started_at if job.status == "processing" else job.queued_at
    limit = timedelta(seconds=get_settings().job_stale_seconds)
    return job.status in ("queued", "processing") and (since is None or at - since > limit)


def claim(job_id: uuid.UUID) -> bool:
    """queued -> processing, or reclaim a stale `processing` job. False if someone else has it."""
    with unit_of_work() as session:
        job = session.scalars(
            select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update(skip_locked=True)
        ).first()
        if job is None:
            return False
        if job.status == "queued" or (job.status == "processing" and is_stale(job)):
            job.status = "processing"
            job.started_at = now()
            job.attempts += 1
            job.processed_rows = 0
            job.error_code = job.error_message = None
            return True
        return False


def _set_progress(job_id: uuid.UUID, processed: int) -> None:
    with unit_of_work() as session:
        session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id, ProcessingJob.status == "processing")
            .values(processed_rows=processed)
        )


def fail(job_id: uuid.UUID, code: str, message: str) -> None:
    with unit_of_work() as session:
        job = session.get(ProcessingJob, job_id, with_for_update=True)
        if job is None or job.status == "completed":
            return
        job.status, job.error_code, job.error_message, job.finished_at = "failed", code, message, now()
        emit(session, job.owner_id, "import.failed", {"job_id": str(job_id), "message": message})
    log.info("job.failed", job_id=str(job_id), error_code=code)


def requeue(job_id: uuid.UUID) -> None:
    """Put a job back in the queue before a transient-error retry."""
    with unit_of_work() as session:
        session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id, ProcessingJob.status == "processing")
            .values(status="queued", queued_at=now())
        )


def _load(job_id: uuid.UUID) -> tuple[ProcessingJob, Upload, bytes] | None:
    with unit_of_work() as session:
        job = session.get(ProcessingJob, job_id)
        if job is None or job.status != "processing":
            return None
        upload = session.get(Upload, job.upload_id)
        content = session.get(UploadContent, job.upload_id)
        if upload is None or content is None:
            return None
        session.expunge_all()
        return job, upload, bytes(content.content)


def run(job_id: uuid.UUID) -> Outcome:
    """Process one job. File problems fail the job; database/broker errors propagate for a retry."""
    if not claim(job_id):
        return Outcome.SKIPPED
    loaded = _load(job_id)
    if loaded is None:
        fail(job_id, *FILE_GONE)
        return Outcome.FAILED
    job, upload, data = loaded
    try:
        records = list(
            reader.iter_records(
                data,
                upload.encoding,
                upload.delimiter,
                upload.header_row,
                upload.column_map,
                len(upload.columns),
            )
        )
    except reader.FileProblem as problem:
        fail(job_id, problem.code, problem.message)
        return Outcome.FAILED

    order = normalize.slash_order([r.values.get("connected_on", "") for r in records])
    s = get_settings()
    with unit_of_work() as session:
        ruleset = load_ruleset(session, job.owner_id)  # the user's own rules apply from the first file on
    result = transform.transform(
        records, order, lambda n: _set_progress(job_id, n), s.progress_every_rows, ruleset=ruleset
    )
    with unit_of_work() as session:
        finished = _finish(session, job_id, job.owner_id, job.upload_id, result, ruleset)
        if finished:
            emit(session, job.owner_id, "import.completed", {"job_id": str(job_id), "rows": result.processed})
    if finished:
        log.info("job.completed", job_id=str(job_id), rows=result.processed)
        return Outcome.COMPLETED
    return Outcome.SKIPPED


def _finish(
    session: Session,
    job_id: uuid.UUID,
    owner_id: uuid.UUID,
    upload_id: uuid.UUID,
    result: transform.Outcome,
    ruleset: Ruleset,
) -> bool:
    job = session.get(ProcessingJob, job_id, with_for_update=True)
    if job is None or job.status != "processing":  # deleted, or another worker reclaimed it
        return False
    session.execute(delete(Connection).where(Connection.job_id == job_id))
    session.execute(delete(RowIssue).where(RowIssue.job_id == job_id))
    # The user's earlier category fixes follow each person into this file.
    overrides.apply_saved(session, owner_id, result.rows)
    rows = [{**row, "job_id": job_id, "owner_id": owner_id} for row in result.rows]
    for start in range(0, len(rows), INSERT_BATCH):
        session.execute(insert(Connection), rows[start : start + INSERT_BATCH])
    issues = [
        {
            "job_id": job_id,
            "owner_id": owner_id,
            "row_number": i.row_number,
            "severity": i.severity,
            "code": i.code,
            "field": i.field,
            "duplicate_of_row": i.duplicate_of_row,
        }
        for i in result.issues
    ]
    for start in range(0, len(issues), INSERT_BATCH):
        session.execute(insert(RowIssue), issues[start : start + INSERT_BATCH])
    job.status = "completed"
    job.processed_rows = result.processed
    job.total_rows = result.processed
    job.valid_rows = len(result.rows)
    job.skipped_rows = result.skipped
    job.duplicate_rows = result.duplicates
    job.warning_rows = result.warning_rows
    job.summary = transform.summarize(result.rows)
    job.rules_version = ruleset.version  # a later rules change makes this stale and re-classifies
    job.finished_at = now()
    # The temporary copy of the file is no longer needed once its results are saved.
    session.execute(delete(UploadContent).where(UploadContent.upload_id == upload_id))
    # One canonical contact per person: link this file's rows to their contacts (creating new people only).
    contacts_sync.after_import(session, owner_id, job_id)
    return True

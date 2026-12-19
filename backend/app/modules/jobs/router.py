import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import ConflictError, UnprocessableError
from app.core.pagination import Page, PageParams, Sort, page_params, sort_params
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.connections import export
from app.modules.connections.filters import ConnectionFilters
from app.modules.connections.repository import SORT_KEYS, ConnectionRepository
from app.modules.connections.rules import CATEGORIES, SENIORITY_LEVELS
from app.modules.connections.ruleset import ruleset_version
from app.modules.connections.schemas import CategoryOut, ConnectionOut, RowIssueOut, issue_out
from app.modules.jobs import service
from app.modules.jobs.models import ProcessingJob
from app.modules.jobs.pipeline import is_stale
from app.modules.jobs.repository import JobRepository
from app.modules.jobs.schemas import JobOut, ProcessRequest
from app.modules.people import service as people
from app.modules.rules import service as rules_service
from app.modules.uploads.repository import UploadRepository

router = APIRouter(prefix="/api/v1", tags=["jobs"])


def _out(db: Session, user: User, job: ProcessingJob) -> JobOut:
    current = ruleset_version(user.rules_revision)
    rules_current = job.status != "completed" or job.rules_version == current
    if not rules_current:
        rules_service.request_reclassify(user.id, current)
    return JobOut.build(
        job,
        retryable=job.status == "failed" or is_stale(job),
        categories=[(k, label) for k, label, _ in rules_service.user_categories(db, user.id)],
        rules_current=rules_current,
    )


def result_filters(
    categories: list[str] = Query([], max_length=20),
    q: str | None = Query(None, max_length=100),
    company: str | None = Query(None, max_length=100),
    company_is: str | None = Query(None, max_length=300),
    seniority: list[str] = Query([], max_length=10),
    connected_from: date | None = Query(None),
    connected_to: date | None = Query(None),
    has_email: bool | None = Query(None),
    missing: list[Literal["company", "position", "email", "profile_url"]] = Query([], max_length=4),
    status: list[str] = Query([], max_length=10),
    country: list[str] = Query([], max_length=50),
    tags: list[str] = Query([], max_length=20),
    follow_up_due: bool | None = Query(None),
    has_notes: bool | None = Query(None),
) -> ConnectionFilters:
    try:
        return ConnectionFilters(
            categories=categories,
            q=q,
            company=company,
            company_is=company_is,
            seniority=seniority,
            connected_from=connected_from,
            connected_to=connected_to,
            has_email=has_email,
            missing=missing,
            status=status,
            country=country,
            tags=tags,
            follow_up_due=follow_up_due,
            has_notes=has_notes,
        )
    except ValidationError as exc:
        first = exc.errors()[0]
        message = str(first["msg"]).removeprefix("Value error, ")
        raise UnprocessableError("request.invalid_filters", message) from None


def completed_job(db: Session, user: User, job_id: uuid.UUID) -> ProcessingJob:
    job = JobRepository(db, user.id).get(job_id)
    if job.status != "completed":
        raise ConflictError("jobs.not_completed", "Results are available once processing has completed.")
    return job


@router.post("/uploads/{upload_id}/process", status_code=status.HTTP_202_ACCEPTED, response_model=JobOut)
def process_upload(
    upload_id: uuid.UUID,
    response: Response,
    body: ProcessRequest | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> JobOut:
    started = service.start(
        db,
        UploadRepository(db, user.id),
        JobRepository(db, user.id),
        upload_id,
        (body or ProcessRequest()).filters,
    )
    if not started.created:
        response.status_code = status.HTTP_200_OK
    return _out(db, user, started.job)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(
    job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> JobOut:
    return _out(db, user, JobRepository(db, user.id).get(job_id))


@router.post("/jobs/{job_id}/retry", status_code=status.HTTP_202_ACCEPTED, response_model=JobOut)
def retry_job(
    job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> JobOut:
    return _out(db, user, service.retry(db, JobRepository(db, user.id), job_id))


@router.get("/jobs/{job_id}/connections", response_model=Page[ConnectionOut])
def list_connections(
    job_id: uuid.UUID,
    filters: ConnectionFilters = Depends(result_filters),
    params: PageParams = Depends(page_params(50)),
    sort: Sort = Depends(sort_params(*SORT_KEYS)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[ConnectionOut]:
    job = completed_job(db, user, job_id)
    rows, total = ConnectionRepository(db, user.id).page(job.id, filters, params, sort)
    return Page[ConnectionOut](
        items=people.with_people(db, user.id, rows),
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/jobs/{job_id}/issues", response_model=Page[RowIssueOut])
def list_issues(
    job_id: uuid.UUID,
    severity: Literal["skipped", "duplicate", "warning"] | None = Query(None),
    params: PageParams = Depends(page_params(50)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[RowIssueOut]:
    job = completed_job(db, user, job_id)
    rows, total = ConnectionRepository(db, user.id).issues(job.id, params, severity)
    return Page[RowIssueOut](
        items=[issue_out(r) for r in rows], total=total, page=params.page, page_size=params.page_size
    )


@router.get("/jobs/{job_id}/export.csv")
def export_csv(
    job_id: uuid.UUID,
    filters: ConnectionFilters = Depends(result_filters),
    sort: Sort = Depends(sort_params(*SORT_KEYS)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> StreamingResponse:
    job = completed_job(db, user, job_id)
    # Read everything inside this request's transaction, then stream the text out.
    connections = list(
        ConnectionRepository(db, user.id).stream(job.id, filters, sort, get_settings().export_max_rows)
    )
    saved = people.records(db, user.id, (c.profile_key for c in connections))
    lines = list(export.rows(connections, rules_service.category_labels(db, user.id), saved))
    filename = f"connectiq-results-{job.id.hex[:8]}.csv"
    return StreamingResponse(
        iter(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/meta/categories", response_model=list[CategoryOut])
def categories() -> list[CategoryOut]:
    return [CategoryOut(key=c.key, label=c.label) for c in CATEGORIES]


@router.get("/meta/seniority", response_model=list[CategoryOut])
def seniority_levels() -> list[CategoryOut]:
    return [CategoryOut(key=level.key, label=level.label) for level in SENIORITY_LEVELS]

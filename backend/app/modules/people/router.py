"""Notes, status, country, follow-ups and contact history per person, and importing them from a CSV."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import not_found
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.connections.models import Connection
from app.modules.jobs.router import completed_job
from app.modules.people import importer, service
from app.modules.people.schemas import (
    ContactEventIn,
    ImportResultOut,
    PeopleOptionsOut,
    PeopleSummaryOut,
    PersonIn,
    PersonOut,
)
from app.modules.uploads.reader import FileProblem

router = APIRouter(prefix="/api/v1", tags=["people"])


def _connection(db: Session, user: User, job_id: uuid.UUID, connection_id: uuid.UUID) -> Connection:
    job = completed_job(db, user, job_id)
    found = db.scalars(
        select(Connection).where(
            Connection.owner_id == user.id, Connection.job_id == job.id, Connection.id == connection_id
        )
    ).first()
    if found is None:
        raise not_found()
    return found


@router.get("/people/options", response_model=PeopleOptionsOut)
def options(user: User = Depends(current_user), db: Session = Depends(get_session)) -> PeopleOptionsOut:
    """Statuses and channels, and the countries and tags the user has saved (for filters)."""
    return service.options(db, user.id)


@router.post("/people/import", response_model=ImportResultOut)
def import_people(
    file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ImportResultOut:
    """Add to what is saved about people from a CSV with a profile URL column. Never clears anything."""
    limit = get_settings().max_upload_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise FileProblem(
            "file.too_large",
            f"That file is larger than {get_settings().max_upload_mb} MB, which is the limit.",
        )
    return importer.apply(db, user.id, importer.parse(data, file.filename))


@router.get("/jobs/{job_id}/people/summary", response_model=PeopleSummaryOut)
def summary(
    job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> PeopleSummaryOut:
    job = completed_job(db, user, job_id)
    return service.job_summary(db, user.id, job.id, date.today())


@router.get("/jobs/{job_id}/connections/{connection_id}/person", response_model=PersonOut)
def get_person(
    job_id: uuid.UUID,
    connection_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PersonOut:
    connection = _connection(db, user, job_id, connection_id)
    return service.person_out(db, user.id, connection.profile_key)


@router.put("/jobs/{job_id}/connections/{connection_id}/person", response_model=PersonOut)
def save_person(
    job_id: uuid.UUID,
    connection_id: uuid.UUID,
    body: PersonIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PersonOut:
    """Save the person's details. They apply to this person in every file, including later exports."""
    key = service.require_key(_connection(db, user, job_id, connection_id))
    service.save(db, user.id, key, body)
    return service.person_out(db, user.id, key)


@router.delete("/jobs/{job_id}/connections/{connection_id}/person", status_code=status.HTTP_204_NO_CONTENT)
def forget_person(
    job_id: uuid.UUID,
    connection_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    """Delete everything saved about this person, contact history included."""
    key = service.require_key(_connection(db, user, job_id, connection_id))
    service.forget(db, user.id, key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/jobs/{job_id}/connections/{connection_id}/person/events",
    status_code=status.HTTP_201_CREATED,
    response_model=PersonOut,
)
def add_event(
    job_id: uuid.UUID,
    connection_id: uuid.UUID,
    body: ContactEventIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PersonOut:
    """Log a contact. It updates the last-contacted date and moves an early status forward."""
    key = service.require_key(_connection(db, user, job_id, connection_id))
    service.add_event(db, user.id, key, body)
    return service.person_out(db, user.id, key)


@router.delete("/people/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete_event(db, user.id, event_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

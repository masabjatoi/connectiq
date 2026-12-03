import uuid

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.pagination import Page, PageParams, page_params
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.jobs.repository import JobRepository
from app.modules.uploads import reader, service
from app.modules.uploads.repository import UploadRepository
from app.modules.uploads.schemas import UploadOut

router = APIRouter(prefix="/api/v1/uploads", tags=["uploads"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=UploadOut)
def upload_file(
    response: Response,
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> UploadOut:
    limit = get_settings().max_upload_bytes
    data = file.file.read(limit + 1)  # never more than the limit plus one byte into memory
    if len(data) > limit:
        raise reader.FileProblem(
            "file.too_large",
            f"That file is larger than {get_settings().max_upload_mb} MB, which is the limit.",
        )
    uploads = UploadRepository(db, user.id)
    accepted = service.accept(db, uploads, data, file.filename)
    job = JobRepository(db, user.id).by_upload(accepted.upload.id)
    if accepted.duplicate:
        response.status_code = status.HTTP_200_OK
    return UploadOut.build(accepted.upload, job=job, duplicate=accepted.duplicate)


@router.get("", response_model=Page[UploadOut])
def list_uploads(
    params: PageParams = Depends(page_params(20)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[UploadOut]:
    uploads = UploadRepository(db, user.id)
    items = list(uploads.list_newest(limit=params.page_size, offset=params.offset))
    jobs = JobRepository(db, user.id).by_uploads([u.id for u in items])
    return Page[UploadOut](
        items=[UploadOut.build(u, job=jobs.get(u.id)) for u in items],
        total=uploads.count(),
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/{upload_id}", response_model=UploadOut)
def get_upload(
    upload_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> UploadOut:
    upload = UploadRepository(db, user.id).get(upload_id)
    return UploadOut.build(upload, job=JobRepository(db, user.id).by_upload(upload.id))


@router.delete("/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload(
    upload_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    uploads = UploadRepository(db, user.id)
    service.delete(db, uploads, uploads.get(upload_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)

"""LinkedIn archive import, the match review queue, and message history on a contact (Phase 7)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.pagination import Page, PageParams, page_params
from app.db.session import get_session
from app.modules.archive import reader, service
from app.modules.archive.schemas import (
    ApplyIn,
    ArchiveImportOut,
    ConversationOut,
    HistoryOut,
    InvitationOut,
    MessageOut,
    ResolveIn,
    ReviewOut,
)
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.contacts import service as contacts

router = APIRouter(prefix="/api/v1", tags=["archive"])


@router.post("/archive-imports", status_code=status.HTTP_201_CREATED, response_model=ArchiveImportOut)
def upload_archive(
    response: Response,
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ArchiveImportOut:
    """Read the archive and return a preview. Nothing is imported until it is applied."""
    s = get_settings()
    data = file.file.read(s.max_archive_bytes + 1)
    if len(data) > s.max_archive_bytes:
        raise reader.ArchiveProblem(
            "archive.too_large", f"That file is larger than {s.max_archive_mb} MB, which is the limit."
        )
    imp, created = service.upload(db, user.id, data, file.filename)
    if not created:
        response.status_code = status.HTTP_200_OK
    return ArchiveImportOut.build(imp, duplicate=not created)


@router.get("/archive-imports", response_model=list[ArchiveImportOut])
def list_archive_imports(
    user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[ArchiveImportOut]:
    return [ArchiveImportOut.build(i) for i in service.list_imports(db, user.id)]


@router.get("/archive-imports/{import_id}", response_model=ArchiveImportOut)
def get_archive_import(
    import_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ArchiveImportOut:
    return ArchiveImportOut.build(service.get(db, user.id, import_id))


@router.post("/archive-imports/{import_id}/apply", response_model=ArchiveImportOut)
def apply_archive_import(
    import_id: uuid.UUID,
    body: ApplyIn | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ArchiveImportOut:
    imp = service.apply(db, user.id, import_id, import_connections=(body or ApplyIn()).import_connections)
    return ArchiveImportOut.build(imp)


@router.delete("/archive-imports/{import_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_archive_import(
    import_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.discard(db, user.id, import_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/match-reviews", response_model=Page[ReviewOut])
def list_match_reviews(
    review_status: Literal["open", "linked", "created", "dismissed"] = Query("open", alias="status"),
    params: PageParams = Depends(page_params()),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[ReviewOut]:
    rows, total = service.list_reviews(db, user.id, review_status, params.offset, params.page_size)
    return Page(
        items=[ReviewOut.build(r, c) for r, c in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.post("/match-reviews/{review_id}/resolve", response_model=ReviewOut)
def resolve_match_review(
    review_id: uuid.UUID,
    body: ResolveIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ReviewOut:
    review = service.resolve_review(db, user.id, review_id, body.action, body.contact_id)
    return ReviewOut.build(*service.review_row(db, user.id, review.id))


@router.get("/contacts/{contact_id}/history", response_model=HistoryOut)
def contact_history(
    contact_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> HistoryOut:
    """Imported messages and invitations with this person, newest conversation first."""
    contact = contacts.get_contact(db, user.id, contact_id)
    convs, invitations = service.contact_history(db, user.id, contact.id)
    return HistoryOut(
        messages_sent=contact.messages_sent,
        messages_received=contact.messages_received,
        first_message_at=contact.first_message_at,
        last_message_at=contact.last_message_at,
        last_reply_at=contact.last_reply_at,
        conversations=[
            ConversationOut(
                id=c.id,
                title=c.title,
                folder=c.folder,
                message_count=c.message_count,
                first_message_at=c.first_message_at,
                last_message_at=c.last_message_at,
                messages=[MessageOut.build(m) for m in msgs],
            )
            for c, msgs in convs
        ],
        invitations=[InvitationOut.build(i) for i in invitations],
    )

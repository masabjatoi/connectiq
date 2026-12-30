"""Outreach CRM and follow-ups (Phase 9). Nothing here sends anything: you send, then record it."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, page_params
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.contacts.models import Contact
from app.modules.founders import service as founders
from app.modules.outreach import inbox, service
from app.modules.outreach.models import CHANNELS, PURPOSES, STATUSES, OutreachMessage
from app.modules.outreach.schemas import (
    DraftEdit,
    DraftIn,
    FollowUpOut,
    FollowUpsOut,
    LogMessageIn,
    MessageOut,
    OptionOut,
    OptionsOut,
    OutreachIn,
    OutreachOut,
    OutreachPage,
    OutreachUpdate,
    ReplyIn,
    SentIn,
    ThreadDetail,
    ThreadOut,
    ThreadPage,
)

router = APIRouter(prefix="/api/v1", tags=["outreach"])

Today = Query(..., alias="today", description="Your local date.")


def _full(db: Session, owner_id: uuid.UUID, outreach_id: uuid.UUID, today: date) -> OutreachOut:
    o = service.get(db, owner_id, outreach_id)
    c = db.get(Contact, o.contact_id)
    assert c is not None
    return OutreachOut.build(o, c, today, service.messages(db, o.id))


@router.get("/outreach/options", response_model=OptionsOut)
def options(user: User = Depends(current_user)) -> OptionsOut:
    return OptionsOut(
        statuses=[OptionOut(key=k, label=v) for k, v in STATUSES],
        manual_statuses=list(service.MANUAL_STATUSES),
        purposes=[OptionOut(key=k, label=v) for k, v in PURPOSES],
        channels=list(CHANNELS),
    )


@router.get("/outreach", response_model=OutreachPage)
def list_outreach(
    today: date = Today,
    status_: str | None = Query(None, alias="status", max_length=40),
    purpose: str | None = Query(None, max_length=40),
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=200),
    open_only: bool = False,
    page: PageParams = Depends(page_params(25)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OutreachPage:
    rows, total = service.list_outreach(
        db,
        user.id,
        service.ListFilters(
            status=status_,
            purpose=purpose,
            contact_id=contact_id,
            q=q,
            open_only=open_only,
            opportunity_id=opportunity_id,
        ),
        today,
        page.offset,
        page.page_size,
    )
    ids = [o.id for o, _ in rows]
    with_drafts = set(
        db.scalars(
            select(OutreachMessage.outreach_id).where(
                OutreachMessage.outreach_id.in_(ids), OutreachMessage.state.in_(("draft", "approved"))
            )
        )
    )
    return OutreachPage(
        items=[OutreachOut.build(o, c, today, has_draft=o.id in with_drafts) for o, c in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
        counts=service.counts_by_status(db, user.id, today),
    )


@router.post("/outreach", response_model=OutreachOut, status_code=status.HTTP_201_CREATED)
def create(
    body: OutreachIn,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OutreachOut:
    o = service.create(
        db,
        user.id,
        body.contact_id,
        purpose=body.purpose,
        channel=body.channel,
        objective_key=body.objective_key,
        notes=body.notes,
        with_draft=body.with_draft,
        today=today,
        opportunity_id=body.opportunity_id,
        reason=body.reason,
    )
    return _full(db, user.id, o.id, today)


@router.post("/outreach/log", response_model=OutreachOut, status_code=status.HTTP_201_CREATED)
def log_message(
    body: LogMessageIn,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OutreachOut:
    """Log an email or message you already sent or received. ConnectIQ sends nothing."""
    o, _ = service.log_message(
        db,
        user.id,
        body.contact_id,
        purpose=body.purpose,
        channel=body.channel,
        direction=body.direction,
        body=body.body,
        occurred_at=body.occurred_at,
        response=body.response,
        subject=body.subject,
        today=today,
        opportunity_id=body.opportunity_id,
    )
    founders.contact_changed(db, user.id, o.contact_id)
    return _full(db, user.id, o.id, today)


@router.get("/outreach/{outreach_id}", response_model=OutreachOut)
def get_one(
    outreach_id: uuid.UUID,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OutreachOut:
    return _full(db, user.id, outreach_id, today)


@router.patch("/outreach/{outreach_id}", response_model=OutreachOut)
def update(
    outreach_id: uuid.UUID,
    body: OutreachUpdate,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OutreachOut:
    values = body.model_dump(exclude_unset=True, exclude={"clear_follow_up"})
    if body.clear_follow_up:
        values["next_follow_up_on"] = None
    service.update(db, user.id, outreach_id, values)
    return _full(db, user.id, outreach_id, today)


@router.delete("/outreach/{outreach_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(
    outreach_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete(db, user.id, outreach_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/outreach/{outreach_id}/drafts", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def add_draft(
    outreach_id: uuid.UUID,
    body: DraftIn,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> MessageOut:
    return MessageOut.build(service.add_draft(db, user.id, outreach_id, body.body, body.subject, today))


@router.put("/outreach/{outreach_id}/messages/{message_id}", response_model=MessageOut)
def edit_draft(
    outreach_id: uuid.UUID,
    message_id: uuid.UUID,
    body: DraftEdit,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> MessageOut:
    return MessageOut.build(service.edit_draft(db, user.id, outreach_id, message_id, body.body, body.subject))


@router.delete("/outreach/{outreach_id}/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(
    outreach_id: uuid.UUID,
    message_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    service.delete_draft(db, user.id, outreach_id, message_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/outreach/{outreach_id}/messages/{message_id}/approve", response_model=MessageOut)
def approve(
    outreach_id: uuid.UUID,
    message_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> MessageOut:
    return MessageOut.build(service.approve(db, user.id, outreach_id, message_id))


@router.post("/outreach/{outreach_id}/messages/{message_id}/sent", response_model=MessageOut)
def mark_sent(
    outreach_id: uuid.UUID,
    message_id: uuid.UUID,
    body: SentIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> MessageOut:
    """Record that you sent this approved message yourself. ConnectIQ does not send it."""
    m = service.mark_sent(db, user.id, outreach_id, message_id, body.sent_at)
    founders.contact_changed(db, user.id, service.get(db, user.id, outreach_id).contact_id)
    return MessageOut.build(m)


@router.post(
    "/outreach/{outreach_id}/replies", response_model=MessageOut, status_code=status.HTTP_201_CREATED
)
def log_reply(
    outreach_id: uuid.UUID,
    body: ReplyIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> MessageOut:
    m = service.log_reply(
        db, user.id, outreach_id, body=body.body, received_at=body.received_at, response=body.response
    )
    founders.contact_changed(db, user.id, service.get(db, user.id, outreach_id).contact_id)
    return MessageOut.build(m)


@router.get("/follow-ups", response_model=FollowUpsOut)
def follow_ups(
    today: date = Today, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> FollowUpsOut:
    groups = service.follow_ups(db, user.id, today)
    return FollowUpsOut(date=today, **{k: [FollowUpOut.build(f) for f in v] for k, v in groups.items()})


@router.get("/inbox", response_model=ThreadPage)
def inbox_threads(
    show: inbox.Show = "all",
    q: str | None = Query(None, max_length=200),
    pg: PageParams = Depends(page_params(30)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ThreadPage:
    """Your conversations, latest first: imported LinkedIn chats and messages sent or logged through outreach."""
    rows, total, counts = inbox.listing(db, user.id, show, q, pg.offset, pg.page_size)
    return ThreadPage(
        items=[ThreadOut.build(t) for t in rows],
        total=total,
        page=pg.page,
        page_size=pg.page_size,
        counts=counts,
    )


@router.get("/inbox/{key}", response_model=ThreadDetail)
def inbox_thread(
    key: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ThreadDetail:
    return ThreadDetail.opened(inbox.open_thread(db, user.id, key))

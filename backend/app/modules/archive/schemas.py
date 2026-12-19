import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.modules.archive.models import ArchiveImport, Conversation, Invitation, MatchReview, Message


class ArchiveImportOut(BaseModel):
    id: uuid.UUID
    filename: str
    size_bytes: int
    status: str
    owner_detected: bool
    preview: dict[str, Any]
    result: dict[str, Any]
    connections_upload_id: uuid.UUID | None
    created_at: datetime
    applied_at: datetime | None
    duplicate: bool = False

    @classmethod
    def build(cls, imp: ArchiveImport, *, duplicate: bool = False) -> "ArchiveImportOut":
        return cls(
            id=imp.id,
            filename=imp.filename,
            size_bytes=imp.size_bytes,
            status=imp.status,
            owner_detected=imp.owner_profile_key is not None,
            preview=imp.preview or {},
            result=imp.result or {},
            connections_upload_id=imp.connections_upload_id,
            created_at=imp.created_at,
            applied_at=imp.applied_at,
            duplicate=duplicate,
        )


class ApplyIn(BaseModel):
    import_connections: bool = True


class CandidateOut(BaseModel):
    contact_id: uuid.UUID
    full_name: str | None
    why: str


class ReviewOut(BaseModel):
    id: uuid.UUID
    reason: str
    status: str
    display_name: str | None
    profile_url: str | None
    candidates: list[CandidateOut]
    conversation_title: str | None
    conversation_messages: int
    last_message_at: datetime | None
    resolved_contact_id: uuid.UUID | None
    resolved_by: str | None

    @classmethod
    def build(cls, r: MatchReview, c: Conversation) -> "ReviewOut":
        return cls(
            id=r.id,
            reason=r.reason,
            status=r.status,
            display_name=r.display_name,
            profile_url=f"https://www.linkedin.com/{r.profile_key}" if r.profile_key else None,
            candidates=[CandidateOut(**x) for x in r.candidates],
            conversation_title=c.title,
            conversation_messages=c.message_count,
            last_message_at=c.last_message_at,
            resolved_contact_id=r.resolved_contact_id,
            resolved_by=r.resolved_by,
        )


class ResolveIn(BaseModel):
    action: Literal["link", "create", "dismiss"]
    contact_id: uuid.UUID | None = None


class MessageOut(BaseModel):
    id: uuid.UUID
    direction: str
    sender_name: str | None
    sent_at: datetime | None
    subject: str | None
    body: str | None
    has_attachments: bool

    @classmethod
    def build(cls, m: Message) -> "MessageOut":
        return cls(
            id=m.id,
            direction=m.direction,
            sender_name=m.sender_name,
            sent_at=m.sent_at,
            subject=m.subject,
            body=m.body,
            has_attachments=m.has_attachments,
        )


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str | None
    folder: str | None
    message_count: int
    first_message_at: datetime | None
    last_message_at: datetime | None
    messages: list[MessageOut]


class InvitationOut(BaseModel):
    id: uuid.UUID
    direction: str
    sent_at: datetime | None
    message: str | None

    @classmethod
    def build(cls, i: Invitation) -> "InvitationOut":
        return cls(id=i.id, direction=i.direction, sent_at=i.sent_at, message=i.message)


class HistoryOut(BaseModel):
    messages_sent: int
    messages_received: int
    first_message_at: datetime | None
    last_message_at: datetime | None
    last_reply_at: datetime | None
    conversations: list[ConversationOut]
    invitations: list[InvitationOut]

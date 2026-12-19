"""LinkedIn archive imports (Phase 7): conversations, messages, invitations and the match review queue.

- `archive_imports` is one uploaded archive: previewed, then applied (or discarded). Its raw files live in
  `archive_files` only until then.
- `conversations`, `messages` and `invitations` are what the archive said, never edited. Re-importing never
  duplicates them: each carries a fingerprint (`source_ref`) unique per owner.
- `conversation_participants` says who else was in a conversation and which contact that is. Only an exact profile
  URL links automatically; everything else waits in `match_reviews` for the user. Names never link anyone.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

ARCHIVE_STATUSES = ("previewed", "applied", "discarded")
MATCH_METHODS = ("profile_url", "manual")
REVIEW_KINDS = ("participant",)
REVIEW_REASONS = ("not_a_connection", "no_profile_url")
REVIEW_STATUSES = ("open", "linked", "created", "dismissed")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class ArchiveImport(IdMixin, TimestampMixin, Base):
    __tablename__ = "archive_imports"
    __table_args__ = (
        UniqueConstraint("owner_id", "sha256", name="uq_archive_imports_owner_sha256"),
        CheckConstraint(_in("status", ARCHIVE_STATUSES), name="status"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(Text)  # display only
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="previewed", server_default="previewed")
    owner_profile_key: Mapped[str | None] = mapped_column(Text)
    members: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    # Counts only (no names, no message text), recomputed on every preview.
    preview: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    connections_upload_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("uploads.id", ondelete="SET NULL")
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArchiveFile(Base):
    """A raw file from the archive, kept only until the import is applied or discarded."""

    __tablename__ = "archive_files"

    archive_import_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("archive_imports.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(Text, primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


class Conversation(IdMixin, TimestampMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("owner_id", "external_id", name="uq_conversations_owner_external_id"),
        Index("ix_conversations_owner_last_message_at", "owner_id", "last_message_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(Text)  # LinkedIn's conversation id
    title: Mapped[str | None] = mapped_column(Text)
    folder: Mapped[str | None] = mapped_column(Text)
    first_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("import_batches.id", ondelete="SET NULL"))


class ConversationParticipant(IdMixin, Base):
    """Someone other than the owner in a conversation, and the contact they are (once known)."""

    __tablename__ = "conversation_participants"
    __table_args__ = (
        CheckConstraint(_in("match_method", MATCH_METHODS), name="match_method"),
        CheckConstraint("profile_key IS NOT NULL OR name IS NOT NULL OR placeholder", name="identified"),
        Index(
            "uq_conversation_participants_key",
            "conversation_id",
            "profile_key",
            unique=True,
            postgresql_where=text("profile_key IS NOT NULL"),
        ),
        Index(
            "uq_conversation_participants_name",
            "conversation_id",
            "name",
            unique=True,
            postgresql_where=text("profile_key IS NULL"),
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    profile_key: Mapped[str | None] = mapped_column(Text, index=True)
    name: Mapped[str | None] = mapped_column(Text)
    # A conversation with nobody else named (a deleted account, a LinkedIn notice) gets one placeholder participant.
    placeholder: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    match_method: Mapped[str | None] = mapped_column(Text)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(IdMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("owner_id", "source_ref", name="uq_messages_owner_source_ref"),
        CheckConstraint("direction in ('outbound', 'inbound')", name="direction"),
        Index("ix_messages_conversation_sent_at", "conversation_id", "sent_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    source_ref: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(Text)
    sender_name: Mapped[str | None] = mapped_column(Text)
    sender_profile_key: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    folder: Mapped[str | None] = mapped_column(Text)
    has_attachments: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("import_batches.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Invitation(IdMixin, Base):
    __tablename__ = "invitations"
    __table_args__ = (
        UniqueConstraint("owner_id", "source_ref", name="uq_invitations_owner_source_ref"),
        CheckConstraint("direction in ('outgoing', 'incoming')", name="direction"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source_ref: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(Text)
    counterpart_name: Mapped[str | None] = mapped_column(Text)
    counterpart_profile_key: Mapped[str | None] = mapped_column(Text, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message: Mapped[str | None] = mapped_column(Text)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("import_batches.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MatchReview(IdMixin, TimestampMixin, Base):
    """Someone the archive mentions who could not be linked to a contact by profile URL."""

    __tablename__ = "match_reviews"
    __table_args__ = (
        UniqueConstraint("owner_id", "kind", "subject_id", name="uq_match_reviews_subject"),
        CheckConstraint(_in("kind", REVIEW_KINDS), name="kind"),
        CheckConstraint(_in("reason", REVIEW_REASONS), name="reason"),
        CheckConstraint(_in("status", REVIEW_STATUSES), name="status"),
        Index("ix_match_reviews_owner_status", "owner_id", "status"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    archive_import_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("archive_imports.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text, default="participant", server_default="participant")
    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversation_participants.id", ondelete="CASCADE")
    )
    reason: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    profile_key: Mapped[str | None] = mapped_column(Text)
    # Suggestions only: [{"contact_id", "full_name", "why"}]. Never applied without the user.
    candidates: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")
    resolved_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL")
    )
    resolved_by: Mapped[str | None] = mapped_column(Text)  # user | auto (a later import added the person)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

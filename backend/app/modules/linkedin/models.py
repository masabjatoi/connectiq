"""Your LinkedIn account connection and the posts ConnectIQ publishes to it through LinkedIn's official API.

One connection per ConnectIQ user. Tokens are stored encrypted and never returned by the API. The permissions
LinkedIn actually granted are kept exactly as LinkedIn returned them: requesting a permission is not having it.

A publication is one attempt to put one approved post on LinkedIn at a time you chose. LinkedIn's API has no
scheduling, so the worker publishes when the time comes. Status moves scheduled -> publishing -> published, or to
failed, or to needs_check when LinkedIn may have received the post but didn't confirm it (a timeout or server
error): then you look on LinkedIn and say what happened, so a post is never published twice by a blind retry.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

ACCOUNT_STATUSES = ("connected", "expired", "revoked", "error")

PUBLICATION_STATUSES: tuple[tuple[str, str], ...] = (
    ("scheduled", "Scheduled"),
    ("publishing", "Publishing"),
    ("published", "Published"),
    ("failed", "Failed"),
    ("needs_check", "Check on LinkedIn"),
    ("cancelled", "Cancelled"),
)
PUBLICATION_STATUS_KEYS = tuple(k for k, _ in PUBLICATION_STATUSES)
PUBLICATION_STATUS_LABELS = dict(PUBLICATION_STATUSES)
# At most one of these per post: the guard against publishing the same post twice.
ACTIVE = ("scheduled", "publishing", "needs_check")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class LinkedInAccount(IdMixin, TimestampMixin, Base):
    __tablename__ = "linkedin_accounts"
    __table_args__ = (CheckConstraint(_in("status", ACCOUNT_STATUSES), name="status"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    member_id: Mapped[str] = mapped_column(
        Text
    )  # the OpenID `sub`: the person urn is urn:li:person:<member_id>
    name: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    picture_url: Mapped[str | None] = mapped_column(Text)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)  # as granted by LinkedIn
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)  # only partner apps get one
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default="connected")
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class LinkedInPublication(IdMixin, TimestampMixin, Base):
    __tablename__ = "linkedin_publications"
    __table_args__ = (
        CheckConstraint(_in("status", PUBLICATION_STATUS_KEYS), name="status"),
        CheckConstraint("attempts >= 0", name="attempts"),
        Index(
            "uq_linkedin_publications_one_active",
            "post_id",
            unique=True,
            postgresql_where=text(f"status in ({', '.join(repr(v) for v in ACTIVE)})"),
        ),
        Index("ix_linkedin_publications_due", "status", "next_attempt_at"),
        Index("ix_linkedin_publications_owner", "owner_id", "created_at"),
        Index(
            "uq_linkedin_publications_urn",
            "linkedin_urn",
            unique=True,
            postgresql_where=text("linkedin_urn IS NOT NULL"),
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("linkedin_accounts.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(Text, default="scheduled")
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    commentary: Mapped[str] = mapped_column(Text)  # exactly the text sent, fixed when scheduled
    visibility: Mapped[str] = mapped_column(Text, default="PUBLIC")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    linkedin_urn: Mapped[str | None] = mapped_column(Text)  # from LinkedIn's x-restli-id header
    published_url: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)


class PublicationEvent(IdMixin, Base):
    """Every step of a publication, for its history and for troubleshooting."""

    __tablename__ = "linkedin_publication_events"

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    publication_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("linkedin_publications.id", ondelete="CASCADE"), index=True
    )
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

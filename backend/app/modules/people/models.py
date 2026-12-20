"""What the user knows about a person, kept apart from any one file.

A person is identified by the owner and the normalized profile URL (`profile_key`, `in/<slug>`), the same key that
matches people across uploads. So notes, status, country, follow-ups and contact history survive a newer LinkedIn
export: the new file's results show them for everyone it still contains, and nothing is lost for people it no
longer contains. Deleting an upload never deletes these records.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

STATUSES: tuple[tuple[str, str], ...] = (
    ("not_contacted", "Not contacted"),
    ("to_contact", "To contact"),
    ("contacted", "Contacted"),
    ("replied", "Replied"),
    ("in_conversation", "In conversation"),
    ("not_interested", "Not interested"),
    ("do_not_contact", "Do not contact"),
)
STATUS_KEYS = tuple(k for k, _ in STATUSES)
STATUS_LABELS = dict(STATUSES)
DEFAULT_STATUS = "not_contacted"

CHANNELS: tuple[tuple[str, str], ...] = (
    ("linkedin", "LinkedIn"),
    ("email", "Email"),
    ("call", "Call"),
    ("meeting", "Meeting"),
    ("other", "Other"),
)
CHANNEL_KEYS = tuple(k for k, _ in CHANNELS)
DIRECTIONS = ("outbound", "inbound")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class Person(IdMixin, TimestampMixin, Base):
    __tablename__ = "people"
    __table_args__ = (
        UniqueConstraint("owner_id", "profile_key", name="uq_people_owner_key"),
        CheckConstraint(_in("status", STATUS_KEYS), name="status"),
        CheckConstraint("score is null or (score >= 0 and score <= 100)", name="score"),
        Index("ix_people_owner_status", "owner_id", "status"),
        Index("ix_people_owner_follow_up", "owner_id", "next_follow_up"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    profile_key: Mapped[str] = mapped_column(Text)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), unique=True)
    country: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default=DEFAULT_STATUS, server_default=DEFAULT_STATUS)
    score: Mapped[int | None] = mapped_column(SmallInteger)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    notes: Mapped[str | None] = mapped_column(Text)
    next_follow_up: Mapped[date | None] = mapped_column(Date)
    last_contacted_on: Mapped[date | None] = mapped_column(Date)


class ContactEvent(IdMixin, Base):
    """One contact with a person: a message sent or received, a call, a meeting."""

    __tablename__ = "contact_events"
    __table_args__ = (
        CheckConstraint(_in("channel", CHANNEL_KEYS), name="channel"),
        CheckConstraint(_in("direction", DIRECTIONS), name="direction"),
        Index("ix_contact_events_owner_key", "owner_id", "profile_key", "occurred_on"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    profile_key: Mapped[str] = mapped_column(Text)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    occurred_on: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

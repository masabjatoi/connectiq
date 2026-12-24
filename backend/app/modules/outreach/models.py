"""Outreach CRM (Phase 9): outreach records, their message threads, and follow-ups.

- `outreach_records`: one piece of outreach to one contact for one purpose (a job, a referral, a collaboration...).
  A contact can have many; closing one never deletes it.
- `outreach_messages`: the thread of a record, in order: drafts, messages you sent, replies you received. Nothing is
  ever overwritten: a new message is a new row. A draft must be approved before it can be marked as sent, and
  ConnectIQ never sends anything itself: "sent" means you sent it and told the app.

A follow-up exists only when you set one, with your reason for writing again. "Follow-up due" is computed from its
date, so no background job is needed.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

STATUSES: tuple[tuple[str, str], ...] = (
    ("not_contacted", "Not contacted"),
    ("researching", "Researching"),
    ("draft_ready", "Draft ready"),
    ("awaiting_approval", "Awaiting approval"),
    ("contacted", "Contacted"),
    ("awaiting_response", "Awaiting response"),
    ("replied", "Replied"),
    ("interested", "Interested"),
    ("not_interested", "Not interested"),
    ("follow_up_due", "Time to write again"),
    ("meeting_scheduled", "Meeting scheduled"),
    ("opportunity_identified", "Opportunity identified"),
    ("closed", "Closed"),
    ("do_not_contact", "Do not contact"),
)
STATUS_KEYS = tuple(k for k, _ in STATUSES)
STATUS_LABELS = dict(STATUSES)
# Statuses after which nothing more is expected.
FINISHED = ("not_interested", "closed", "do_not_contact")

PURPOSES: tuple[tuple[str, str], ...] = (
    ("job", "Job opportunity"),
    ("referral", "Referral"),
    ("freelance", "Freelance or contract work"),
    ("consulting", "Consulting"),
    ("collaboration", "Startup collaboration"),
    ("networking", "Networking"),
    ("follow_up", "Continuing a conversation"),
    ("other", "Other"),
)
PURPOSE_KEYS = tuple(k for k, _ in PURPOSES)
PURPOSE_LABELS = dict(PURPOSES)

CHANNELS = ("linkedin", "email", "call", "meeting", "other")
DIRECTIONS = ("outbound", "inbound")
MESSAGE_STATES = ("draft", "approved", "sent", "received")
RESPONSES = ("none", "positive", "neutral", "negative")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class Outreach(IdMixin, TimestampMixin, Base):
    __tablename__ = "outreach_records"
    __table_args__ = (
        CheckConstraint(_in("status", STATUS_KEYS), name="status"),
        CheckConstraint(_in("purpose", PURPOSE_KEYS), name="purpose"),
        CheckConstraint(_in("channel", CHANNELS), name="channel"),
        CheckConstraint(_in("response", RESPONSES), name="response"),
        CheckConstraint("follow_up_count >= 0", name="follow_up_count"),
        Index("ix_outreach_records_owner_status", "owner_id", "status"),
        Index(
            "ix_outreach_records_owner_follow_up",
            "owner_id",
            "next_follow_up_on",
            postgresql_where=text("next_follow_up_on is not null"),
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(Text)
    objective_key: Mapped[str | None] = mapped_column(Text)  # the daily objective it came from, if any
    channel: Mapped[str] = mapped_column(Text, default="linkedin", server_default="linkedin")
    status: Mapped[str] = mapped_column(Text, default="researching", server_default="researching")
    next_follow_up_on: Mapped[date | None] = mapped_column(Date)
    follow_up_reason: Mapped[str | None] = mapped_column(Text)  # why write again; yours, never suggested
    follow_up_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[str] = mapped_column(Text, default="none", server_default="none")
    notes: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The opportunity this outreach is about (a referral for a job, a call about a contract), if any (Phase 10).
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="SET NULL"), index=True
    )


class OutreachMessage(IdMixin, TimestampMixin, Base):
    __tablename__ = "outreach_messages"
    __table_args__ = (
        CheckConstraint(_in("direction", DIRECTIONS), name="direction"),
        CheckConstraint(_in("channel", CHANNELS), name="channel"),
        CheckConstraint(_in("state", MESSAGE_STATES), name="state"),
        # Drafts and approvals are yours; received messages are theirs.
        CheckConstraint(
            "(direction = 'outbound' and state in ('draft', 'approved', 'sent'))"
            " or (direction = 'inbound' and state = 'received')",
            name="direction_state",
        ),
        CheckConstraint("state <> 'sent' or approved_at is not null", name="sent_needs_approval"),
        Index("ix_outreach_messages_outreach", "outreach_id", "created_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    outreach_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("outreach_records.id", ondelete="CASCADE"))
    direction: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, default="manual", server_default="manual")  # manual | template
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When you sent it (outbound) or they sent it (inbound).
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

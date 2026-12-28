"""Activities (Phase 11): the work you do that isn't already an outreach thread or an opportunity.

Tasks, calls, meetings, recruiter conversations, referrals, networking, research and notes, each linkable to a contact,
a company, an opportunity and an outreach. Emails and LinkedIn DMs with your contacts are kept as outreach threads
(Phase 9), so they have one home; an activity of kind email or linkedin_dm is for someone who isn't a contact
(`with_name`).

One status vocabulary covers activities, outreach and opportunities on the work view and the log (see `status.py`).
"Follow-up due" is never stored: it is computed from `follow_up_on`, so it can't go stale.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

KINDS: tuple[tuple[str, str], ...] = (
    ("task", "Task"),
    ("email", "Email"),
    ("linkedin_dm", "LinkedIn message"),
    ("call", "Call"),
    ("meeting", "Meeting"),
    ("recruiter_conversation", "Recruiter conversation"),
    ("referral", "Referral"),
    ("networking", "Networking"),
    ("research", "Research"),
    ("note", "Note"),
    ("other", "Other"),
)
KIND_KEYS = tuple(k for k, _ in KINDS)
KIND_LABELS = dict(KINDS)
# Kinds that are messages: with a contact they belong in an outreach thread.
MESSAGE_KINDS = ("email", "linkedin_dm")

STATUSES: tuple[tuple[str, str], ...] = (
    ("planned", "Planned"),
    ("in_progress", "In progress"),
    ("waiting", "Waiting for response"),
    ("completed", "Completed"),
    ("rejected", "Rejected"),
    ("archived", "Archived"),
)
STATUS_KEYS = tuple(k for k, _ in STATUSES)
OPEN = ("planned", "in_progress", "waiting")

PRIORITIES = ("low", "normal", "high")
DIRECTIONS = ("outbound", "inbound")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class Activity(IdMixin, TimestampMixin, Base):
    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint(_in("kind", KIND_KEYS), name="kind"),
        CheckConstraint(_in("status", STATUS_KEYS), name="status"),
        CheckConstraint(_in("priority", PRIORITIES), name="priority"),
        CheckConstraint(f"direction is null or {_in('direction', DIRECTIONS)}", name="direction"),
        CheckConstraint("length(title) between 1 and 300", name="title_length"),
        Index("ix_activities_owner_status", "owner_id", "status"),
        Index("ix_activities_owner_due", "owner_id", "due_on"),
        Index("ix_activities_owner_follow_up", "owner_id", "follow_up_on"),
        Index("ix_activities_owner_occurred", "owner_id", "occurred_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text, default="task")
    title: Mapped[str] = mapped_column(Text)
    details: Mapped[str | None] = mapped_column(Text)
    # Who it was with, when that person isn't one of your contacts (a recruiter you met, a hiring manager...).
    with_name: Mapped[str | None] = mapped_column(Text)
    direction: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="planned")
    priority: Mapped[str] = mapped_column(Text, default="normal", server_default="normal")
    due_on: Mapped[date | None] = mapped_column(Date)
    follow_up_on: Mapped[date | None] = mapped_column(Date)
    # When it happened (a call, a meeting, a note); for a task, when it was done.
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    # A founder this was done for (public engagement, an introduction), on Founder intelligence.
    founder_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("founders.id", ondelete="SET NULL"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="SET NULL"), index=True
    )
    outreach_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("outreach_records.id", ondelete="SET NULL"), index=True
    )

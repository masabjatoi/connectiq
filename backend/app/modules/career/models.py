"""Career records (Phase 10): opportunities and job applications, interview stages, resume versions, saved items.

- `opportunities`: a job, contract, freelance lead, referral, collaboration... and, once you apply, its application:
  how you applied, with which resume, where it stands and what to do next. Linked to a company (shared with your
  contacts) and optionally to the contact who referred you or posted it.
- `interview_stages`: the steps of one application, in order.
- `resume_versions`: the resumes you use, so each application records which one went out.
- `saved_items`: saved LinkedIn posts, articles, job posts and research notes, linkable to a person, a company, an
  opportunity or an outreach. `saved_media` holds a saved post's pictures. Research results are kept here too, so a person is only researched again on request.

Records imported from the LinkedIn archive carry an `external_key` (the LinkedIn job or post id), unique per owner,
so importing the same archive again adds nothing twice.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

KINDS: tuple[tuple[str, str], ...] = (
    ("job", "Job (type not known)"),
    ("full_time", "Full-time job"),
    ("part_time", "Part-time job"),
    ("contract", "Remote contract"),
    ("freelance", "Freelance"),
    ("consulting", "Consulting"),
    ("collaboration", "Startup collaboration"),
    ("referral", "Referral"),
    ("other", "Other"),
)
KIND_KEYS = tuple(k for k, _ in KINDS)

STATUSES: tuple[tuple[str, str], ...] = (
    ("saved", "Saved"),
    ("interested", "Interested"),
    ("preparing", "Preparing"),
    ("applied", "Applied"),
    ("interviewing", "Interviewing"),
    ("offer", "Offer"),
    ("accepted", "Accepted"),
    ("rejected", "Rejected"),
    ("withdrawn", "Withdrawn"),
    ("archived", "Archived"),
)
STATUS_KEYS = tuple(k for k, _ in STATUSES)
CLOSED = ("accepted", "rejected", "withdrawn", "archived")
# Statuses that mean you applied (for "which companies have I applied to?").
APPLIED_OR_LATER = ("applied", "interviewing", "offer", "accepted", "rejected")

METHODS: tuple[tuple[str, str], ...] = (
    ("linkedin_easy_apply", "LinkedIn Easy Apply"),
    ("linkedin", "LinkedIn"),
    ("company_site", "Company website"),
    ("email", "Email"),
    ("referral", "Referral"),
    ("recruiter", "Through a recruiter"),
    ("other", "Other"),
)
METHOD_KEYS = tuple(k for k, _ in METHODS)
ARRANGEMENTS = ("remote", "hybrid", "onsite", "unknown")
SOURCES = ("manual", "linkedin_archive", "research")
STAGE_OUTCOMES = ("scheduled", "waiting", "passed", "failed", "cancelled")
ITEM_KINDS: tuple[tuple[str, str], ...] = (
    ("post", "LinkedIn post"),
    ("article", "Article"),
    ("job_post", "Job post"),
    ("research", "Research"),
    ("note", "Note"),
    ("other", "Other"),
)
ITEM_KIND_KEYS = tuple(k for k, _ in ITEM_KINDS)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class ResumeVersion(IdMixin, TimestampMixin, Base):
    __tablename__ = "resume_versions"
    __table_args__ = (
        Index("uq_resume_versions_owner_name", "owner_id", text("lower(name)"), unique=True),
        CheckConstraint(_in("source", SOURCES), name="source"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    target_role: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)  # where the file lives (Drive, Dropbox...); no upload here
    notes: Mapped[str | None] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    source: Mapped[str] = mapped_column(Text, default="manual", server_default="manual")


class Opportunity(IdMixin, TimestampMixin, Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        Index(
            "uq_opportunities_owner_external",
            "owner_id",
            "external_key",
            unique=True,
            postgresql_where=text("external_key is not null"),
        ),
        Index("ix_opportunities_owner_status", "owner_id", "status"),
        Index(
            "ix_opportunities_owner_next_action",
            "owner_id",
            "next_action_on",
            postgresql_where=text("next_action_on is not null"),
        ),
        CheckConstraint(_in("kind", KIND_KEYS), name="kind"),
        CheckConstraint(_in("status", STATUS_KEYS), name="status"),
        CheckConstraint(
            f"application_method is null or {_in('application_method', METHOD_KEYS)}", name="method"
        ),
        CheckConstraint(_in("work_arrangement", ARRANGEMENTS), name="work_arrangement"),
        CheckConstraint(_in("source", SOURCES), name="source"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text, default="job", server_default="job")
    title: Mapped[str] = mapped_column(Text)
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    company_name: Mapped[str | None] = mapped_column(
        Text
    )  # as written; the company record may spell it differently
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    country: Mapped[str | None] = mapped_column(Text)
    work_arrangement: Mapped[str] = mapped_column(Text, default="unknown", server_default="unknown")
    source_url: Mapped[str | None] = mapped_column(Text)
    external_key: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="saved", server_default="saved")
    application_method: Mapped[str | None] = mapped_column(Text)
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resume_versions.id", ondelete="SET NULL"), index=True
    )
    discovered_on: Mapped[date | None] = mapped_column(Date)
    applied_on: Mapped[date | None] = mapped_column(Date)
    deadline: Mapped[date | None] = mapped_column(Date)
    next_action: Mapped[str | None] = mapped_column(Text)
    next_action_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, default="manual", server_default="manual")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InterviewStage(IdMixin, TimestampMixin, Base):
    __tablename__ = "interview_stages"
    __table_args__ = (
        CheckConstraint(_in("outcome", STAGE_OUTCOMES), name="outcome"),
        Index("ix_interview_stages_opportunity", "opportunity_id", "position"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    name: Mapped[str] = mapped_column(Text)  # "Recruiter screen", "Technical", "Final"...
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text, default="scheduled", server_default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text)


CONTENT_STATUSES = ("collected", "unavailable")
MEDIA_ROLES = ("avatar", "image", "link")


class SavedItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "saved_items"
    __table_args__ = (
        Index(
            "uq_saved_items_owner_external",
            "owner_id",
            "external_key",
            unique=True,
            postgresql_where=text("external_key is not null"),
        ),
        Index("ix_saved_items_owner_saved_at", "owner_id", "saved_at"),
        CheckConstraint(_in("kind", ITEM_KIND_KEYS), name="kind"),
        CheckConstraint(_in("source", SOURCES), name="source"),
        CheckConstraint(_in("content_status", CONTENT_STATUSES), name="content_status"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text, default="post", server_default="post")
    title: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    external_key: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(Text, default="manual", server_default="manual")
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="SET NULL"), index=True
    )
    # For research: the sources and the searches run, so the result can be read later without searching again.
    # For a LinkedIn post: data["post"] is what's shown around its text (author, likes, link, repost).
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    body: Mapped[str | None] = mapped_column(Text)  # the post's own text
    content_status: Mapped[str | None] = mapped_column(Text)  # null: not looked up yet
    content_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SavedMedia(IdMixin, Base):
    """A picture of a saved post, kept here so nothing is loaded from LinkedIn when you read it."""

    __tablename__ = "saved_media"
    __table_args__ = (
        UniqueConstraint("item_id", "role", "position", name="uq_saved_media_item_role_position"),
        CheckConstraint(_in("role", MEDIA_ROLES), name="role"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("saved_items.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    content_type: Mapped[str] = mapped_column(Text)
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)

"""Content Studio (Phase 12): LinkedIn posts from idea to published, with every version kept.

A post has one status from idea to archived, an optional planned date, and a history: each change to its title or
text, each status change and each restore is a numbered revision with a snapshot, so nothing written is ever lost and
publishing history is the status changes to "published". ConnectIQ never publishes: you post on LinkedIn yourself
and mark the post published.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

STATUSES: tuple[tuple[str, str], ...] = (
    ("idea", "Idea"),
    ("draft", "Draft"),
    ("planned", "Planned"),
    ("ready_for_review", "Ready for review"),
    ("approved", "Approved"),
    ("published", "Published"),
    ("archived", "Archived"),
)
STATUS_KEYS = tuple(k for k, _ in STATUSES)
STATUS_LABELS = dict(STATUSES)
# Still to be written, reviewed or posted.
OPEN = ("idea", "draft", "planned", "ready_for_review", "approved")
# Statuses that need a date: a post you planned is planned for a day.
NEEDS_DATE = ("planned", "approved")

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("career_story", "Career story"),
    ("technical", "Technical"),
    ("lessons", "Lessons learned"),
    ("industry", "Industry insight"),
    ("project", "Project showcase"),
    ("job_search", "Job search"),
    ("opinion", "Opinion"),
    ("announcement", "Announcement"),
    ("other", "Other"),
)
CATEGORY_KEYS = tuple(k for k, _ in CATEGORIES)
CATEGORY_LABELS = dict(CATEGORIES)

REVISION_KINDS = ("created", "edited", "assistant", "restored", "status")

LINKEDIN_LIMIT = 3000  # characters LinkedIn allows in a post


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class ContentPost(IdMixin, TimestampMixin, Base):
    __tablename__ = "content_posts"
    __table_args__ = (
        CheckConstraint(_in("status", STATUS_KEYS), name="status"),
        CheckConstraint(f"category is null or {_in('category', CATEGORY_KEYS)}", name="category"),
        CheckConstraint("length(title) between 1 and 300", name="title_length"),
        Index("ix_content_posts_owner_status", "owner_id", "status"),
        Index("ix_content_posts_owner_planned", "owner_id", "planned_for"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text)  # the topic or working title; not posted
    body: Mapped[str | None] = mapped_column(Text)  # the post as it would appear on LinkedIn
    category: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="idea")
    planned_for: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)  # yours; never posted
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_url: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1"
    )  # the latest revision number


class ContentRevision(IdMixin, Base):
    __tablename__ = "content_revisions"
    __table_args__ = (
        CheckConstraint(_in("kind", REVISION_KINDS), name="kind"),
        UniqueConstraint("post_id", "number", name="uq_content_revisions_post_number"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    # A snapshot of the post after this change.
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

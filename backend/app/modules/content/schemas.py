import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.content.models import (
    CATEGORY_KEYS,
    CATEGORY_LABELS,
    LINKEDIN_LIMIT,
    STATUS_KEYS,
    STATUS_LABELS,
    ContentPost,
    ContentRevision,
)

Status = Literal[STATUS_KEYS]  # type: ignore[valid-type]
Category = Literal[CATEGORY_KEYS]  # type: ignore[valid-type]


def _text(v: Any) -> Any:
    if isinstance(v, str):
        v = v.replace("\r\n", "\n").strip()
        return v or None
    return v


class _Clean(BaseModel):
    @field_validator("title", "body", "notes", "published_url", mode="before", check_fields=False)
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return _text(v)

    @field_validator("published_url", check_fields=False)
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v and not v.lower().startswith(("https://", "http://")):
            raise ValueError("must be a web address starting with https://")
        return v


class PostIn(_Clean):
    title: str = Field(min_length=1, max_length=300)
    body: str | None = Field(None, max_length=20000)
    category: Category | None = None
    status: Status = "idea"
    planned_for: date | None = None
    notes: str | None = Field(None, max_length=8000)
    published_url: str | None = Field(None, max_length=2000)


class PostUpdate(_Clean):
    """Only the fields you send change; send null to clear one."""

    title: str | None = Field(None, min_length=1, max_length=300)
    body: str | None = Field(None, max_length=20000)
    category: Category | None = None
    status: Status | None = None
    planned_for: date | None = None
    notes: str | None = Field(None, max_length=8000)
    published_url: str | None = Field(None, max_length=2000)
    published_at: datetime | None = None
    # "assistant" when you keep a version the assistant suggested; the history says so.
    source: Literal["manual", "assistant"] = "manual"
    # Optional words for the history ("tightened the opening").
    revision_note: str | None = Field(None, max_length=300)


class RevisionOut(BaseModel):
    id: uuid.UUID
    number: int
    kind: str
    title: str
    body: str | None
    from_status: str | None
    to_status: str | None
    note: str | None
    created_at: datetime

    @classmethod
    def build(cls, r: ContentRevision) -> "RevisionOut":
        return cls(
            id=r.id,
            number=r.number,
            kind=r.kind,
            title=r.title,
            body=r.body,
            from_status=r.from_status,
            to_status=r.to_status,
            note=r.note,
            created_at=r.created_at,
        )


class PostOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str | None
    category: str | None
    category_label: str | None
    status: str
    status_label: str
    planned_for: date | None
    notes: str | None
    published_at: datetime | None
    published_url: str | None
    revision: int
    characters: int
    over_limit: bool  # longer than LinkedIn allows
    overdue: bool  # planned for a day that has passed and not published
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, p: ContentPost, today: date) -> "PostOut":
        chars = len(p.body or "")
        return cls(
            id=p.id,
            title=p.title,
            body=p.body,
            category=p.category,
            category_label=CATEGORY_LABELS.get(p.category) if p.category else None,
            status=p.status,
            status_label=STATUS_LABELS[p.status],
            planned_for=p.planned_for,
            notes=p.notes,
            published_at=p.published_at,
            published_url=p.published_url,
            revision=p.revision,
            characters=chars,
            over_limit=chars > LINKEDIN_LIMIT,
            overdue=bool(
                p.planned_for and p.planned_for < today and p.status not in ("published", "archived")
            ),
            created_at=p.created_at,
            updated_at=p.updated_at,
        )


class PostDetail(PostOut):
    history: list[RevisionOut]


class PostPage(BaseModel):
    items: list[PostOut]
    total: int
    page: int
    page_size: int


class Option(BaseModel):
    key: str
    label: str


class ContentOptions(BaseModel):
    statuses: list[Option]
    categories: list[Option]
    limit: int  # LinkedIn's character limit


class DayOut(BaseModel):
    day: date
    posts: list[PostOut]


class CalendarOut(BaseModel):
    start: date
    end: date
    days: list[DayOut]
    unscheduled: list[PostOut]  # open posts with no date: ideas and drafts to place
    counts: dict[str, int]  # per status, for the posts in the range


class OverviewOut(BaseModel):
    next_post: PostOut | None  # the next one planned from today on
    overdue: list[PostOut]  # planned for a past day, not published
    this_week: list[PostOut]  # Monday to Sunday of today's week, by day
    week_start: date
    week_end: date
    published_this_month: int
    in_review: int  # ready for review or approved


class ImproveIn(BaseModel):
    instruction: str | None = Field(None, max_length=500)  # "shorter", "stronger opening"...


class ImproveOut(BaseModel):
    """A suggestion only: nothing is saved until you keep it (PATCH with source "assistant")."""

    original: str
    suggestion: str
    characters: int
    based_on_revision: int

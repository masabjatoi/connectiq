import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.activity.models import DIRECTIONS, KIND_KEYS, KIND_LABELS, PRIORITIES, STATUS_KEYS, Activity
from app.modules.activity.service import Applied, Contacted, LogEntry, Report, Section, WorkItem
from app.modules.activity.status import UNIFIED_LABELS, activity_status

Kind = Literal[KIND_KEYS]  # type: ignore[valid-type]
Status = Literal[STATUS_KEYS]  # type: ignore[valid-type]
Priority = Literal[PRIORITIES]  # type: ignore[valid-type]
Direction = Literal[DIRECTIONS]  # type: ignore[valid-type]


def _text(v: Any) -> Any:
    if isinstance(v, str):
        v = v.replace("\r\n", "\n").strip()
        return v or None
    return v


class _Clean(BaseModel):
    @field_validator("title", "details", "with_name", mode="before", check_fields=False)
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return _text(v)


class ActivityIn(_Clean):
    kind: Kind = "task"
    title: str = Field(min_length=1, max_length=300)
    details: str | None = Field(None, max_length=8000)
    with_name: str | None = Field(None, max_length=200)
    direction: Direction | None = None
    status: Status | None = None
    priority: Priority = "normal"
    due_on: date | None = None
    follow_up_on: date | None = None
    occurred_at: datetime | None = None
    contact_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    outreach_id: uuid.UUID | None = None


class ActivityUpdate(_Clean):
    """Only the fields you send change; send null to clear one."""

    kind: Kind | None = None
    title: str | None = Field(None, min_length=1, max_length=300)
    details: str | None = Field(None, max_length=8000)
    with_name: str | None = Field(None, max_length=200)
    direction: Direction | None = None
    status: Status | None = None
    priority: Priority | None = None
    due_on: date | None = None
    follow_up_on: date | None = None
    occurred_at: datetime | None = None
    contact_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    outreach_id: uuid.UUID | None = None


class Ref(BaseModel):
    id: uuid.UUID
    name: str


def _ref(id_: uuid.UUID | None, names: dict[uuid.UUID, str]) -> Ref | None:
    return Ref(id=id_, name=names.get(id_) or "(no name)") if id_ else None


class ActivityOut(BaseModel):
    id: uuid.UUID
    kind: str
    kind_label: str
    title: str
    details: str | None
    with_name: str | None
    direction: str | None
    status: str
    unified_status: str
    unified_label: str
    priority: str
    due_on: date | None
    follow_up_on: date | None
    occurred_at: datetime | None
    completed_at: datetime | None
    overdue: bool
    contact: Ref | None
    company: Ref | None
    opportunity: Ref | None
    outreach_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, a: Activity, today: date, names: dict[str, dict[uuid.UUID, str]]) -> "ActivityOut":
        unified = activity_status(a, today)
        open_ = a.status in ("planned", "in_progress", "waiting")
        return cls(
            id=a.id,
            kind=a.kind,
            kind_label=KIND_LABELS.get(a.kind, a.kind),
            title=a.title,
            details=a.details,
            with_name=a.with_name,
            direction=a.direction,
            status=a.status,
            unified_status=unified,
            unified_label=UNIFIED_LABELS[unified],
            priority=a.priority,
            due_on=a.due_on,
            follow_up_on=a.follow_up_on,
            occurred_at=a.occurred_at,
            completed_at=a.completed_at,
            overdue=open_ and any(d is not None and d < today for d in (a.due_on, a.follow_up_on)),
            contact=_ref(a.contact_id, names["contact"]),
            company=_ref(a.company_id, names["company"]),
            opportunity=_ref(a.opportunity_id, names["opportunity"]),
            outreach_id=a.outreach_id,
            created_at=a.created_at,
            updated_at=a.updated_at,
        )


class ActivityPage(BaseModel):
    items: list[ActivityOut]
    total: int
    page: int
    page_size: int


class Option(BaseModel):
    key: str
    label: str


class ActivityOptions(BaseModel):
    kinds: list[Option]
    statuses: list[Option]
    unified_statuses: list[Option]
    priorities: list[str]
    log_sources: list[Option]
    periods: list[Option]


class WorkItemOut(BaseModel):
    source: str
    id: uuid.UUID
    kind: str
    kind_label: str
    title: str
    status: str
    status_label: str
    detail_status: str
    date: date | None
    date_label: str | None
    priority: str
    contact_id: uuid.UUID | None
    contact_name: str | None
    company_id: uuid.UUID | None
    company_name: str | None
    opportunity_id: uuid.UUID | None

    @classmethod
    def build(cls, i: WorkItem) -> "WorkItemOut":
        return cls(
            **{k: getattr(i, k) for k in WorkItem.__dataclass_fields__}, status_label=UNIFIED_LABELS[i.status]
        )


SECTION_LABELS = {
    "overdue": "Overdue",
    "today": "Due today",
    "upcoming": "Next 7 days",
    "in_progress": "In progress",
    "waiting": "Waiting for a response",
    "planned": "Planned, no date",
}


class SectionOut(BaseModel):
    key: str
    label: str
    total: int
    items: list[WorkItemOut]


class WorkOut(BaseModel):
    today: date
    sections: list[SectionOut]

    @classmethod
    def build(cls, today: date, sections: dict[str, Section]) -> "WorkOut":
        return cls(
            today=today,
            sections=[
                SectionOut(
                    key=k,
                    label=SECTION_LABELS[k],
                    total=s.total,
                    items=[WorkItemOut.build(i) for i in s.items],
                )
                for k, s in sections.items()
            ],
        )


class LogEntryOut(BaseModel):
    at: datetime
    source: str
    record_id: uuid.UUID
    kind_label: str
    title: str
    detail: str | None
    direction: str | None
    status: str | None
    status_label: str | None
    contact_id: uuid.UUID | None
    contact_name: str | None
    company_id: uuid.UUID | None
    company_name: str | None
    opportunity_id: uuid.UUID | None

    @classmethod
    def build(cls, e: LogEntry) -> "LogEntryOut":
        return cls(
            **{k: getattr(e, k) for k in LogEntry.__dataclass_fields__},
            status_label=UNIFIED_LABELS.get(e.status) if e.status else None,
        )


class LogPage(BaseModel):
    items: list[LogEntryOut]
    total: int
    page: int
    page_size: int
    since: date
    until: date


class ContactedOut(BaseModel):
    contact_id: uuid.UUID | None
    name: str
    company: str | None
    channel: str
    at: datetime
    purpose: str | None
    outreach_id: uuid.UUID | None
    replied: bool


class AppliedOut(BaseModel):
    opportunity_id: uuid.UUID
    title: str
    company: str | None
    applied_on: date | None
    status: str
    status_label: str


class ReportOut(BaseModel):
    period: str
    period_label: str
    since: date
    until: date
    contacted: list[ContactedOut]
    replies: int
    applied_in_period: list[AppliedOut]
    applied_all: list[AppliedOut]
    waiting: list[WorkItemOut]
    overdue: list[WorkItemOut]
    completed: list[LogEntryOut]
    next_steps: list[WorkItemOut]

    @classmethod
    def build(cls, r: Report) -> "ReportOut":
        def contacted(c: Contacted) -> ContactedOut:
            return ContactedOut(**{k: getattr(c, k) for k in Contacted.__dataclass_fields__})

        def applied(a: Applied) -> AppliedOut:
            return AppliedOut(**{k: getattr(a, k) for k in Applied.__dataclass_fields__})

        return cls(
            period=r.period,
            period_label=r.period_label,
            since=r.since,
            until=r.until,
            contacted=[contacted(c) for c in r.contacted],
            replies=r.replies,
            applied_in_period=[applied(a) for a in r.applied_in_period],
            applied_all=[applied(a) for a in r.applied_all],
            waiting=[WorkItemOut.build(i) for i in r.waiting],
            overdue=[WorkItemOut.build(i) for i in r.overdue],
            completed=[LogEntryOut.build(e) for e in r.completed],
            next_steps=[WorkItemOut.build(i) for i in r.next_steps],
        )

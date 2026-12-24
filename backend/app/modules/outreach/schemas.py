import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.contacts.models import Contact
from app.modules.outreach.inbox import Opened, Thread
from app.modules.outreach.models import (
    CHANNELS,
    PURPOSE_KEYS,
    PURPOSE_LABELS,
    RESPONSES,
    STATUS_LABELS,
    Outreach,
    OutreachMessage,
)
from app.modules.outreach.service import (
    MANUAL_STATUSES,
    MAX_BODY,
    FollowUp,
    effective_status,
    next_step,
    reply_detected,
    unanswered,
)

Purpose = Literal[PURPOSE_KEYS]  # type: ignore[valid-type]
Channel = Literal[CHANNELS]  # type: ignore[valid-type]
Response = Literal[RESPONSES]  # type: ignore[valid-type]
ManualStatus = Literal[MANUAL_STATUSES]  # type: ignore[valid-type]


def _text(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.replace("\r\n", "\n").strip()
    return v or None


class OutreachIn(BaseModel):
    contact_id: uuid.UUID
    purpose: Purpose
    channel: Channel = "linkedin"
    objective_key: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)
    with_draft: bool = True
    opportunity_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)  # needed when they never answered you

    _clean = field_validator("notes", "reason")(_text)


class OutreachUpdate(BaseModel):
    status: ManualStatus | None = None
    purpose: Purpose | None = None
    channel: Channel | None = None
    next_follow_up_on: date | None = None
    follow_up_reason: str | None = Field(default=None, max_length=500)
    clear_follow_up: bool = False
    notes: str | None = Field(default=None, max_length=4000)
    opportunity_id: uuid.UUID | None = None

    _clean = field_validator("notes", "follow_up_reason")(_text)


class DraftIn(BaseModel):
    """Leave body empty for a starting point to edit."""

    body: str | None = Field(default=None, max_length=MAX_BODY)
    subject: str | None = Field(default=None, max_length=300)

    _clean = field_validator("body", "subject")(_text)


class DraftEdit(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_BODY)
    subject: str | None = Field(default=None, max_length=300)

    _clean = field_validator("subject")(_text)


class SentIn(BaseModel):
    sent_at: datetime | None = None


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_BODY)
    received_at: datetime | None = None
    response: Response = "neutral"


class LogMessageIn(BaseModel):
    """An email or LinkedIn message you already sent, or one you received, logged after the fact."""

    contact_id: uuid.UUID
    purpose: Purpose = "networking"
    channel: Literal["email", "linkedin"] = "email"
    direction: Literal["outbound", "inbound"] = "outbound"
    subject: str | None = Field(default=None, max_length=300)
    body: str = Field(min_length=1, max_length=MAX_BODY)
    occurred_at: datetime | None = None
    response: Response = "neutral"
    opportunity_id: uuid.UUID | None = None

    _clean = field_validator("subject")(_text)


class MessageOut(BaseModel):
    id: uuid.UUID
    direction: str
    channel: str
    state: str
    subject: str | None
    body: str
    source: str
    approved_at: datetime | None
    occurred_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, m: OutreachMessage) -> "MessageOut":
        return cls(
            id=m.id,
            direction=m.direction,
            channel=m.channel,
            state=m.state,
            subject=m.subject,
            body=m.body,
            source=m.source,
            approved_at=m.approved_at,
            occurred_at=m.occurred_at,
            created_at=m.created_at,
            updated_at=m.updated_at,
        )


class ContactBrief(BaseModel):
    id: uuid.UUID
    full_name: str | None
    position: str | None
    company_name: str | None
    profile_url: str | None
    email: str | None

    @classmethod
    def build(cls, c: Contact) -> "ContactBrief":
        return cls(
            id=c.id,
            full_name=c.full_name,
            position=c.position,
            company_name=c.company_name,
            profile_url=c.profile_url,
            email=c.email,
        )


class OutreachOut(BaseModel):
    id: uuid.UUID
    contact: ContactBrief
    purpose: str
    purpose_label: str
    objective_key: str | None
    channel: str
    status: str  # as stored
    effective_status: str  # with "follow_up_due" when the date has come
    status_label: str
    next_follow_up_on: date | None
    follow_up_reason: str | None
    unanswered: bool  # you wrote last; writing again needs a reason
    follow_up_count: int
    last_contacted_at: datetime | None
    last_response_at: datetime | None
    response: str
    notes: str | None
    closed_at: datetime | None
    opportunity_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    next_step: str
    reply_detected_at: datetime | None
    messages: list[MessageOut] | None = None

    @classmethod
    def build(
        cls,
        o: Outreach,
        c: Contact,
        today: date,
        msgs: list[OutreachMessage] | None = None,
        has_draft: bool = False,
    ) -> "OutreachOut":
        eff = effective_status(o, today)
        drafts = has_draft or bool(msgs and any(m.state in ("draft", "approved") for m in msgs))
        return cls(
            id=o.id,
            contact=ContactBrief.build(c),
            purpose=o.purpose,
            purpose_label=PURPOSE_LABELS.get(o.purpose, o.purpose),
            objective_key=o.objective_key,
            channel=o.channel,
            status=o.status,
            effective_status=eff,
            status_label=STATUS_LABELS.get(eff, eff),
            next_follow_up_on=o.next_follow_up_on,
            follow_up_reason=o.follow_up_reason,
            unanswered=unanswered(o),
            follow_up_count=o.follow_up_count,
            last_contacted_at=o.last_contacted_at,
            last_response_at=o.last_response_at,
            response=o.response,
            notes=o.notes,
            closed_at=o.closed_at,
            opportunity_id=o.opportunity_id,
            created_at=o.created_at,
            updated_at=o.updated_at,
            next_step=next_step(o, today, drafts),
            reply_detected_at=reply_detected(o, c),
            messages=[MessageOut.build(m) for m in msgs] if msgs is not None else None,
        )


class OptionOut(BaseModel):
    key: str
    label: str


class OptionsOut(BaseModel):
    statuses: list[OptionOut]
    manual_statuses: list[str]
    purposes: list[OptionOut]
    channels: list[str]


class OutreachPage(BaseModel):
    items: list[OutreachOut]
    total: int
    page: int
    page_size: int
    counts: dict[str, int]


class FollowUpOut(BaseModel):
    kind: str
    contact_id: uuid.UUID
    full_name: str | None
    position: str | None
    company_name: str | None
    due_on: date | None
    outreach_id: uuid.UUID | None
    purpose: str | None
    follow_up_count: int
    note: str

    @classmethod
    def build(cls, f: FollowUp) -> "FollowUpOut":
        return cls(**f.__dict__)


class FollowUpsOut(BaseModel):
    date: date
    overdue: list[FollowUpOut]
    today: list[FollowUpOut]
    upcoming: list[FollowUpOut]
    reply_detected: list[FollowUpOut]
    needs_reply: list[FollowUpOut]


class ThreadOut(BaseModel):
    """One conversation in the inbox: a person, a group, or someone not matched to a contact."""

    key: uuid.UUID
    name: str
    contact_id: uuid.UUID | None
    headline: str | None
    group: bool
    last_at: datetime | None
    last_direction: str
    snippet: str
    sent: int
    received: int

    @classmethod
    def build(cls, t: Thread) -> "ThreadOut":
        c = t.contact
        return cls(
            key=t.key,
            name=t.name,
            contact_id=c.id if c else None,
            headline=" · ".join(x for x in (c.position, c.company_name) if x) or None if c else None,
            group=t.group,
            last_at=t.last_at,
            last_direction=t.last_direction,
            snippet=t.snippet,
            sent=t.sent,
            received=t.received,
        )


class ThreadPage(BaseModel):
    items: list[ThreadOut]
    total: int
    page: int
    page_size: int
    counts: dict[str, int]


class LineOut(BaseModel):
    id: uuid.UUID
    direction: str
    sender: str | None
    at: datetime | None
    subject: str | None
    body: str | None
    has_attachments: bool
    source: str  # linkedin (your archive) | outreach (sent or logged here)
    channel: str


class ThreadDetail(ThreadOut):
    linkedin_url: str | None
    outreach_id: uuid.UUID | None
    messages: list[LineOut]

    @classmethod
    def opened(cls, o: Opened) -> "ThreadDetail":
        return cls(
            **ThreadOut.build(o.thread).model_dump(),
            linkedin_url=o.linkedin_url,
            outreach_id=o.outreach_id,
            messages=[LineOut(**line.__dict__) for line in o.lines],
        )

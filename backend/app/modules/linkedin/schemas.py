"""API shapes for the LinkedIn integration. Tokens never appear in any of them."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.modules.linkedin.capabilities import Capability
from app.modules.linkedin.models import PUBLICATION_STATUS_LABELS, LinkedInPublication, PublicationEvent
from app.modules.linkedin.service import Health


class CapabilityOut(BaseModel):
    key: str
    label: str
    available: bool
    reason: str | None
    action: str | None

    @classmethod
    def build(cls, c: Capability) -> "CapabilityOut":
        return cls(key=c.key, label=c.label, available=c.available, reason=c.reason, action=c.action)


class AccountOut(BaseModel):
    name: str | None
    email: str | None
    picture_url: str | None
    status: str
    scopes: list[str]
    connected_at: datetime
    expires_at: datetime | None
    can_refresh: bool
    last_checked_at: datetime | None
    last_error: str | None


class HealthOut(BaseModel):
    configured: bool
    encryption_ready: bool
    account: AccountOut | None
    capabilities: list[CapabilityOut]
    publications: dict[str, int]
    last_published_at: datetime | None
    actions: list[str]
    api_version: str

    @classmethod
    def build(cls, h: Health, api_version: str) -> "HealthOut":
        a = h.account
        return cls(
            configured=h.configured,
            encryption_ready=h.encryption_ready,
            account=AccountOut(
                name=a.name,
                email=a.email,
                picture_url=a.picture_url,
                status=a.status,
                scopes=list(a.scopes or []),
                connected_at=a.connected_at,
                expires_at=a.expires_at,
                can_refresh=a.refresh_token_enc is not None,
                last_checked_at=a.last_checked_at,
                last_error=a.last_error,
            )
            if a
            else None,
            capabilities=[CapabilityOut.build(c) for c in h.caps],
            publications=h.counts,
            last_published_at=h.last_published_at,
            actions=h.actions,
            api_version=api_version,
        )


class ConnectOut(BaseModel):
    authorize_url: str


class ScheduleIn(BaseModel):
    scheduled_for: datetime | None = None  # none: publish now

    @field_validator("scheduled_for")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("Give the time with its time zone.")
        return v


class CheckIn(BaseModel):
    on_linkedin: bool
    url: str | None = Field(None, max_length=500)

    @field_validator("url")
    @classmethod
    def _linkedin(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip()
        if not v.startswith("https://www.linkedin.com/"):
            raise ValueError("Paste the post's link from linkedin.com.")
        return v


class PublicationOut(BaseModel):
    id: uuid.UUID
    post_id: uuid.UUID
    post_title: str | None = None
    status: str
    status_label: str
    scheduled_for: datetime
    next_attempt_at: datetime
    attempts: int
    commentary: str
    published_at: datetime | None
    published_url: str | None
    linkedin_urn: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime

    @classmethod
    def build(cls, p: LinkedInPublication, title: str | None = None) -> "PublicationOut":
        return cls(
            id=p.id,
            post_id=p.post_id,
            post_title=title,
            status=p.status,
            status_label=PUBLICATION_STATUS_LABELS[p.status],
            scheduled_for=p.scheduled_for,
            next_attempt_at=p.next_attempt_at,
            attempts=p.attempts,
            commentary=p.commentary,
            published_at=p.published_at,
            published_url=p.published_url,
            linkedin_urn=p.linkedin_urn,
            error_code=p.error_code,
            error_message=p.error_message,
            created_at=p.created_at,
        )


class PublicationPage(BaseModel):
    items: list[PublicationOut]
    total: int
    page: int
    page_size: int


class PublicationEventOut(BaseModel):
    from_status: str | None
    to_status: str
    note: str | None
    created_at: datetime

    @classmethod
    def build(cls, e: PublicationEvent) -> "PublicationEventOut":
        return cls(from_status=e.from_status, to_status=e.to_status, note=e.note, created_at=e.created_at)

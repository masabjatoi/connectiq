import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.people.models import STATUS_KEYS

MAX_NOTES = 5000
MAX_TAGS = 10
MAX_TAG = 40
MAX_COUNTRY = 80
MAX_LOCATION = 120
MAX_SUMMARY = 1000

Channel = Literal["linkedin", "email", "call", "meeting", "other"]
Direction = Literal["outbound", "inbound"]


def one_line(value: str | None, limit: int) -> str | None:
    """Trimmed text on one line, at most `limit` characters; blank becomes None."""
    if value is None:
        return None
    text = " ".join(value.split())[:limit]
    return text or None


def clean_notes(value: str | None) -> str | None:
    if value is None:
        return None
    lines = [" ".join(line.split()) for line in value.replace("\r\n", "\n").split("\n")]
    text = "\n".join(lines).strip()[:MAX_NOTES]
    return text or None


def clean_tags(values: list[str]) -> list[str]:
    """Unique tags (case-insensitive), in the order given, each trimmed to MAX_TAG characters."""
    seen: dict[str, str] = {}
    for value in values:
        tag = one_line(value, MAX_TAG)
        if tag and tag.lower() not in seen:
            seen[tag.lower()] = tag
    return list(seen.values())[:MAX_TAGS]


class PersonIn(BaseModel):
    """The whole record as the user wants it. Empty fields clear them."""

    country: str | None = Field(default=None, max_length=MAX_COUNTRY * 2)
    location: str | None = Field(default=None, max_length=MAX_LOCATION * 2)
    status: str = "not_contacted"
    score: int | None = Field(default=None, ge=0, le=100)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS * 2)
    notes: str | None = Field(default=None, max_length=MAX_NOTES * 2)
    next_follow_up: date | None = None
    last_contacted_on: date | None = None

    @field_validator("status")
    @classmethod
    def _status(cls, value: str) -> str:
        if value not in STATUS_KEYS:
            raise ValueError("Unknown status.")
        return value

    @field_validator("country")
    @classmethod
    def _country(cls, value: str | None) -> str | None:
        return one_line(value, MAX_COUNTRY)

    @field_validator("location")
    @classmethod
    def _location(cls, value: str | None) -> str | None:
        return one_line(value, MAX_LOCATION)

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        return clean_tags(value)

    @field_validator("notes")
    @classmethod
    def _notes(cls, value: str | None) -> str | None:
        return clean_notes(value)


class PersonSummary(BaseModel):
    """What a results row shows about the person. Notes themselves stay in the person view."""

    country: str | None
    status: str
    score: int | None
    tags: list[str]
    next_follow_up: date | None
    last_contacted_on: date | None
    has_notes: bool


class ContactEventIn(BaseModel):
    occurred_on: date
    channel: Channel = "linkedin"
    direction: Direction = "outbound"
    summary: str | None = Field(default=None, max_length=MAX_SUMMARY * 2)

    @field_validator("summary")
    @classmethod
    def _summary(cls, value: str | None) -> str | None:
        return clean_notes(value[:MAX_SUMMARY] if value else value)


class ContactEventOut(BaseModel):
    id: uuid.UUID
    occurred_on: date
    channel: str
    direction: str
    summary: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class PersonOut(BaseModel):
    profile_key: str | None
    saved: bool  # False: nothing saved yet for this person (the defaults are shown)
    country: str | None
    location: str | None
    status: str
    score: int | None
    tags: list[str]
    notes: str | None
    next_follow_up: date | None
    last_contacted_on: date | None
    updated_at: datetime | None
    events: list[ContactEventOut]


class OptionOut(BaseModel):
    key: str
    label: str


class ValueCount(BaseModel):
    value: str
    count: int


class PeopleOptionsOut(BaseModel):
    statuses: list[OptionOut]
    channels: list[OptionOut]
    countries: list[ValueCount]  # what the user has saved, most used first
    tags: list[ValueCount]


class StatusCount(BaseModel):
    key: str
    label: str
    count: int


class PeopleSummaryOut(BaseModel):
    """Outreach at a glance for one processed file."""

    connections: int
    with_record: int  # people in this file with anything saved
    by_status: list[StatusCount]  # every status; people without a record count as Not contacted
    follow_ups_due: int  # in this file, next follow-up today or earlier
    tracked_not_in_file: int  # saved people this file doesn't contain (no longer connected, or not yet)


class ImportResultOut(BaseModel):
    rows: int
    created: int
    updated: int
    unchanged: int
    skipped: int
    in_your_files: int  # imported people found in at least one of your processed files
    problems: dict[str, int]  # code -> rows
    columns: list[str]  # the columns that were used
    ignored_columns: list[str]

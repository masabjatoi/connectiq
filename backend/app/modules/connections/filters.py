"""The filter model shared by job creation, the results list and the export. Pure; no database here."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.connections.rules import SENIORITY_KEYS
from app.modules.connections.ruleset import is_category_key
from app.modules.people.models import STATUS_KEYS

MissingField = Literal["company", "position", "email", "profile_url"]


class ConnectionFilters(BaseModel):
    categories: list[str] = Field(default_factory=list, max_length=50)
    q: str | None = Field(default=None, max_length=100)
    company: str | None = Field(default=None, max_length=100)
    # Exactly this company (case-insensitive), as chosen in the company view.
    company_is: str | None = Field(default=None, max_length=300)
    seniority: list[str] = Field(default_factory=list, max_length=len(SENIORITY_KEYS))
    connected_from: date | None = None
    connected_to: date | None = None
    has_email: bool | None = None
    missing: list[MissingField] = Field(default_factory=list, max_length=4)
    # What the user saved about people (Phase 5). "Not contacted" includes people with nothing saved.
    status: list[str] = Field(default_factory=list, max_length=len(STATUS_KEYS))
    country: list[str] = Field(default_factory=list, max_length=50)
    tags: list[str] = Field(default_factory=list, max_length=20)
    follow_up_due: bool | None = None  # True: next follow-up today or earlier
    has_notes: bool | None = None

    @property
    def uses_people(self) -> bool:
        return bool(
            self.status
            or self.country
            or self.tags
            or self.follow_up_due is not None
            or self.has_notes is not None
        )

    @field_validator("categories")
    @classmethod
    def _known_categories(cls, value: list[str]) -> list[str]:
        # Shape only: a key of a category the user doesn't have simply matches nothing.
        if not all(is_category_key(v) for v in value):
            raise ValueError("Unknown category.")
        return list(dict.fromkeys(value))

    @field_validator("seniority")
    @classmethod
    def _known_levels(cls, value: list[str]) -> list[str]:
        if any(v not in SENIORITY_KEYS for v in value):
            raise ValueError("Unknown seniority level.")
        return list(dict.fromkeys(value))

    @field_validator("status")
    @classmethod
    def _known_statuses(cls, value: list[str]) -> list[str]:
        if any(v not in STATUS_KEYS for v in value):
            raise ValueError("Unknown status.")
        return list(dict.fromkeys(value))

    @field_validator("country", "tags")
    @classmethod
    def _trimmed(cls, value: list[str]) -> list[str]:
        cleaned = (" ".join(v.split())[:80] for v in value)
        return list(dict.fromkeys(v for v in cleaned if v))

    @field_validator("q", "company", "company_is")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        return value or None

    @model_validator(mode="after")
    def _range(self) -> "ConnectionFilters":
        if self.connected_from and self.connected_to and self.connected_from > self.connected_to:
            raise ValueError("The 'from' date must be on or before the 'to' date.")
        return self


def escape_like(value: str) -> str:
    """Make user text literal inside a LIKE pattern."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

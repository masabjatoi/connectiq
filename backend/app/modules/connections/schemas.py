import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.modules.people.schemas import PersonSummary


class ConnectionOut(BaseModel):
    id: uuid.UUID
    row_number: int
    first_name: str | None
    last_name: str | None
    full_name: str | None
    profile_url: str | None
    email: str | None
    company: str | None
    position: str | None
    connected_on: date | None
    categories: list[str]
    auto_categories: list[str]
    categories_overridden: bool
    seniority: str
    company_key: str | None
    # The canonical contact of this row (Phase 6); None for rows without a profile URL.
    contact_id: uuid.UUID | None = None
    # What the user saved about this person (Phase 5); None when nothing is saved or the row has no profile URL.
    person: PersonSummary | None = None

    model_config = {"from_attributes": True}


class RowIssueOut(BaseModel):
    row_number: int
    severity: str
    code: str
    field: str | None
    duplicate_of_row: int | None
    message: str

    model_config = {"from_attributes": True}


class CategoryOut(BaseModel):
    key: str
    label: str


ISSUE_MESSAGES = {
    "row.no_identity": "Skipped: the row has neither a name nor a profile URL.",
    "row.duplicate": "Skipped: the same profile URL appears in an earlier row.",
    "row.extra_cells": "The row has more cells than the header; the extra cells were ignored.",
    "field.invalid_url": "The URL isn't a LinkedIn profile URL, so it was left empty.",
    "field.invalid_date": "The date couldn't be read, so it was left empty.",
    "field.invalid_email": "The email address isn't valid, so it was left empty.",
    "field.missing_url": "The row has no profile URL; it can't be checked for duplicates.",
}


def issue_out(issue: object) -> RowIssueOut:
    code = issue.code  # type: ignore[attr-defined]
    return RowIssueOut(
        row_number=issue.row_number,  # type: ignore[attr-defined]
        severity=issue.severity,  # type: ignore[attr-defined]
        code=code,
        field=issue.field,  # type: ignore[attr-defined]
        duplicate_of_row=issue.duplicate_of_row,  # type: ignore[attr-defined]
        message=ISSUE_MESSAGES.get(code, "This row has a problem."),
    )


class TitleCountOut(BaseModel):
    title: str
    count: int
    fixed: int


class UnmatchedTitlesOut(BaseModel):
    connections: int  # connections the rules put in Other
    titles: int  # distinct titles among them
    items: list[TitleCountOut]


class ComparedFileOut(BaseModel):
    job_id: uuid.UUID
    upload_id: uuid.UUID
    filename: str
    uploaded_at: datetime
    connections: int


class ChangesOut(BaseModel):
    base: ComparedFileOut | None  # None: no earlier processed file to compare with
    added: int
    removed: int
    in_both: int
    without_url: int


class CompanyOut(BaseModel):
    key: str  # normalized name: what the company is grouped and filtered by
    name: str  # the most common spelling in the file
    count: int
    categories: dict[str, int]
    seniority: dict[str, int]


class MonthCount(BaseModel):
    month: str  # YYYY-MM
    count: int


class LevelCount(BaseModel):
    key: str
    label: str
    count: int


class StatsOut(BaseModel):
    by_month: list[MonthCount]
    by_seniority: list[LevelCount]
    with_date: int
    without_date: int

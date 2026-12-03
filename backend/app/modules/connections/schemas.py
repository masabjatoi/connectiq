import uuid
from datetime import date

from pydantic import BaseModel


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

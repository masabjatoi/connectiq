"""Turn the raw records of one file into connection rows and row issues. Pure: no database, no I/O.

Rules:
- A row with neither a name nor a valid profile URL is skipped (`row.no_identity`).
- Rows are identified by the normalized profile URL. A repeated URL keeps the first row (`row.duplicate`).
- Names are never used to merge rows: different people share names.
- A bad URL, date or email blanks that field and records a warning; the row is kept.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.modules.connections.normalize import (
    clean_text,
    company_key,
    normalize_email,
    normalize_profile_url,
    parse_date,
)
from app.modules.connections.ruleset import BUILTIN, Ruleset
from app.modules.uploads.reader import Record


@dataclass
class Issue:
    row_number: int
    severity: str  # skipped | duplicate | warning
    code: str
    field: str | None = None
    duplicate_of_row: int | None = None


@dataclass
class Outcome:
    rows: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    processed: int = 0
    skipped: int = 0
    duplicates: int = 0
    warning_rows: int = 0


def transform_record(
    record: Record, date_order: str, ruleset: Ruleset = BUILTIN
) -> tuple[dict[str, Any] | None, list[Issue]]:
    v = record.values
    n = record.row_number
    issues: list[Issue] = []
    first, last = clean_text(v.get("first_name")), clean_text(v.get("last_name"))
    raw_url = clean_text(v.get("profile_url"))
    profile = normalize_profile_url(raw_url)
    if raw_url and profile is None:
        issues.append(Issue(n, "warning", "field.invalid_url", "profile_url"))
    if not first and not last and profile is None:
        return None, [Issue(n, "skipped", "row.no_identity")]
    if not raw_url:
        issues.append(Issue(n, "warning", "field.missing_url", "profile_url"))

    raw_date = clean_text(v.get("connected_on"))
    connected_on: date | None = parse_date(raw_date, date_order)
    if raw_date and connected_on is None:
        issues.append(Issue(n, "warning", "field.invalid_date", "connected_on"))
    raw_email = clean_text(v.get("email"))
    email = normalize_email(raw_email)
    if raw_email and email is None:
        issues.append(Issue(n, "warning", "field.invalid_email", "email"))
    if record.extra_cells:
        issues.append(Issue(n, "warning", "row.extra_cells"))

    company, position = clean_text(v.get("company")), clean_text(v.get("position"))
    full_name = " ".join(p for p in (first, last) if p) or None
    classified = ruleset.classify(position)
    categories = list(classified.categories)
    row = {
        "row_number": n,
        "first_name": first,
        "last_name": last,
        "full_name": full_name,
        "profile_url": profile.url if profile else None,
        "profile_key": profile.key if profile else None,
        "email": email,
        "company": company,
        "company_key": company_key(company),
        "position": position,
        "connected_on": connected_on,
        "categories": categories,
        "auto_categories": list(categories),
        "categories_overridden": False,
        "seniority": classified.seniority,
        "search_text": " ".join(p for p in (full_name, company, position) if p).lower(),
    }
    return row, issues


def transform(
    records: Iterable[Record],
    date_order: str,
    on_progress: Callable[[int], None] | None = None,
    progress_every: int = 500,
    ruleset: Ruleset = BUILTIN,
) -> Outcome:
    out = Outcome()
    first_row_for_key: dict[str, int] = {}
    for record in records:
        out.processed += 1
        if on_progress is not None and out.processed % progress_every == 0:
            on_progress(out.processed)
        row, issues = transform_record(record, date_order, ruleset)
        if row is None:
            out.skipped += 1
            out.issues.extend(issues)
            continue
        key = row["profile_key"]
        if key is not None and key in first_row_for_key:
            out.duplicates += 1
            out.issues.append(
                Issue(record.row_number, "duplicate", "row.duplicate", "profile_url", first_row_for_key[key])
            )
            continue
        if key is not None:
            first_row_for_key[key] = record.row_number
        if issues:
            out.warning_rows += 1
            out.issues.extend(issues)
        out.rows.append(row)
    return out


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for row in rows:
        for key in row["categories"]:
            counts[key] = counts.get(key, 0) + 1
    return {
        "categories": counts,
        "with_email": sum(1 for r in rows if r["email"]),
        "missing_company": sum(1 for r in rows if not r["company"]),
        "missing_position": sum(1 for r in rows if not r["position"]),
    }

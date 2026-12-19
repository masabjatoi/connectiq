"""CSV export of results, safe to open in Excel or Google Sheets."""

import csv
import io
from collections.abc import Iterable, Iterator, Mapping

from app.modules.connections.models import Connection
from app.modules.connections.rules import CATEGORY_LABELS, SENIORITY_LABELS
from app.modules.people.models import DEFAULT_STATUS, STATUS_LABELS, Person

HEADER = [
    "First Name",
    "Last Name",
    "Profile URL",
    "Email Address",
    "Company",
    "Position",
    "Connected On",
    "Categories",
    "Seniority",
    # What the user saved about the person (Phase 5)
    "Country",
    "Location",
    "Status",
    "Score",
    "Tags",
    "Next Follow-up",
    "Last Contacted",
    "Notes",
]
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: object) -> str:
    """Spreadsheets run cells that start with = + - @ as formulas; a leading apostrophe makes them text."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def _line(values: list[object]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerow([safe_cell(v) for v in values])
    return buffer.getvalue()


def _person(p: Person | None) -> list[object]:
    if p is None:
        return ["", "", STATUS_LABELS[DEFAULT_STATUS], "", "", "", "", ""]
    return [
        p.country,
        p.location,
        STATUS_LABELS.get(p.status, p.status),
        p.score,
        "; ".join(p.tags),
        p.next_follow_up.isoformat() if p.next_follow_up else "",
        p.last_contacted_on.isoformat() if p.last_contacted_on else "",
        p.notes,
    ]


def rows(
    connections: Iterable[Connection],
    labels: Mapping[str, str] = CATEGORY_LABELS,
    people: Mapping[str, Person] | None = None,
) -> Iterator[str]:
    """CSV lines. `labels`: the user's category labels (built-in and their own). `people`: saved details by key.

    The saved-details columns have the names the people import reads, so an exported file can be edited
    in a spreadsheet and imported back.
    """
    saved = people or {}
    yield "﻿" + _line(list(HEADER))  # BOM: Excel then reads the file as UTF-8
    for c in connections:
        yield _line(
            [
                c.first_name,
                c.last_name,
                c.profile_url,
                c.email,
                c.company,
                c.position,
                c.connected_on.isoformat() if c.connected_on else "",
                "; ".join(labels.get(k, k) for k in c.categories),
                SENIORITY_LABELS.get(c.seniority, c.seniority),
                *_person(saved.get(c.profile_key or "")),
            ]
        )

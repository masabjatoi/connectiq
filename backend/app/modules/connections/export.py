"""CSV export of results, safe to open in Excel or Google Sheets."""

import csv
import io
from collections.abc import Iterable, Iterator, Mapping

from app.modules.connections.models import Connection
from app.modules.connections.rules import CATEGORY_LABELS, SENIORITY_LABELS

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


def rows(connections: Iterable[Connection], labels: Mapping[str, str] = CATEGORY_LABELS) -> Iterator[str]:
    """CSV lines. `labels`: the user's category labels (built-in and their own)."""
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
            ]
        )

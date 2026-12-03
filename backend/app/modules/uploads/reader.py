"""Read an uploaded CSV safely. Everything about the file is untrusted: name, size, encoding, contents.

`inspect` runs during the upload request (fast checks that give the user an immediate answer).
`iter_records` is used by the worker to read every data row.
Messages never quote cell values.
"""

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import PurePath

from app.config import get_settings
from app.core.errors import UnprocessableError
from app.modules.uploads.schema import LABELS, field_for_header

HEADER_SCAN_ROWS = 20
DELIMITERS = (",", ";", "\t")
CSV_FIELD_SIZE_LIMIT = 100_000

csv.field_size_limit(CSV_FIELD_SIZE_LIMIT)


class FileProblem(UnprocessableError):
    """The file can't be used as sent. The message tells the user what to change."""


@dataclass
class Inspection:
    encoding: str
    delimiter: str
    header_row: int  # 0-based record index of the header
    headers: list[str]
    column_map: dict[str, int]  # canonical field -> column index
    unknown_columns: list[str]
    data_rows: int
    warnings: list[str] = field(default_factory=list)


@dataclass
class Record:
    row_number: int  # 1-based record number in the file, as a person counts rows
    values: dict[str, str]  # canonical field -> raw cell text
    extra_cells: bool


def safe_display_name(name: str | None) -> str:
    """A file name kept only as display text: no path, no control characters, at most 255 characters."""
    base = PurePath((name or "").replace("\\", "/")).name
    cleaned = "".join(ch for ch in base if ch.isprintable()).strip()
    return cleaned[:255] or "upload.csv"


def check_extension(name: str | None) -> None:
    if PurePath((name or "").lower()).suffix != ".csv":
        raise FileProblem(
            "file.unsupported_type", "Only .csv files can be uploaded. Export your connections as CSV."
        )


def decode(data: bytes) -> tuple[str, str]:
    if not data.strip():
        raise FileProblem("file.empty", "That file is empty.")
    if b"\x00" in data:
        raise FileProblem(
            "file.not_text",
            "That file isn't a plain CSV (it looks binary or UTF-16). Save it as 'CSV UTF-8' and try again.",
        )
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


def _records(text: str, delimiter: str) -> Iterator[list[str]]:
    try:
        yield from csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    except csv.Error:
        raise FileProblem(
            "file.malformed", "The file couldn't be read as CSV. Check that quotes are closed and try again."
        ) from None


def _find_header(text: str) -> tuple[str, int, list[str]]:
    """Try each delimiter on the first rows; the header is the first row naming at least two known columns."""
    best: tuple[int, str, int, list[str]] | None = None
    for delimiter in DELIMITERS:
        for index, record in enumerate(_records(text, delimiter)):
            if index >= HEADER_SCAN_ROWS:
                break
            matches = len({f for f in (field_for_header(c) for c in record) if f})
            if matches >= 2 and (best is None or matches > best[0]):
                best = (matches, delimiter, index, record)
                break  # the first qualifying row for this delimiter
    if best is None:
        raise FileProblem(
            "file.no_header",
            "We couldn't find the column headers. The file needs a header row such as "
            "'First Name, Last Name, URL, Company, Position, Connected On'.",
        )
    return best[1], best[2], best[3]


def _is_blank(record: list[str]) -> bool:
    return not any(cell.strip() for cell in record)


def inspect(data: bytes, filename: str | None) -> Inspection:
    s = get_settings()
    check_extension(filename)
    if len(data) > s.max_upload_bytes:
        raise FileProblem(
            "file.too_large",
            f"That file is larger than {s.max_upload_mb} MB, which is the limit.",
            details={"limit_mb": s.max_upload_mb},
        )
    text, encoding = decode(data)
    delimiter, header_row, headers = _find_header(text)
    headers = [h.strip() for h in headers]
    if len(headers) > s.max_columns:
        raise FileProblem(
            "file.too_many_columns",
            f"The file has {len(headers)} columns; the limit is {s.max_columns}.",
            details={"found": len(headers), "limit": s.max_columns},
        )

    column_map: dict[str, int] = {}
    unknown: list[str] = []
    for index, header in enumerate(headers):
        key = field_for_header(header)
        if key is None:
            if header:
                unknown.append(header[:100])
        elif key not in column_map:  # a repeated column: the first one wins
            column_map[key] = index

    missing = [k for k in s.csv_required_columns if k not in column_map]
    if missing:
        names = ", ".join(LABELS.get(k, k) for k in missing)
        raise FileProblem(
            "file.missing_columns",
            f"The file is missing required columns: {names}.",
            details={"missing": missing, "labels": [LABELS.get(k, k) for k in missing]},
        )

    data_rows = 0
    for index, record in enumerate(_records(text, delimiter)):
        if index <= header_row or _is_blank(record):
            continue
        data_rows += 1
        if data_rows > s.max_rows:
            raise FileProblem(
                "file.too_many_rows",
                f"The file has more than {s.max_rows:,} rows; the limit is {s.max_rows:,}.",
                details={"limit": s.max_rows},
            )
    if data_rows == 0:
        raise FileProblem("file.no_rows", "The file has a header row but no data rows.")

    warnings = ["file.unknown_columns"] if unknown else []
    if encoding != "utf-8":
        warnings.append("file.not_utf8")
    return Inspection(encoding, delimiter, header_row, headers, column_map, unknown, data_rows, warnings)


def iter_records(
    data: bytes, encoding: str, delimiter: str, header_row: int, column_map: dict[str, int], header_count: int
) -> Iterator[Record]:
    text = data.decode("utf-8-sig" if encoding == "utf-8" else encoding)
    for index, record in enumerate(_records(text, delimiter)):
        if index <= header_row or _is_blank(record):
            continue
        values = {key: (record[col] if col < len(record) else "") for key, col in column_map.items()}
        extra = len(record) > header_count and any(c.strip() for c in record[header_count:])
        yield Record(index + 1, values, extra)

"""Import what you already know about people from a CSV, as an update.

The file needs a LinkedIn profile URL column; every other column is optional. People are matched by the normalized
profile URL, the same key that matches them across LinkedIn exports. The import only adds and updates:

- an empty cell never clears what is saved;
- notes are appended below the saved notes (unless the saved notes already contain them);
- tags are added to the saved tags;
- the last-contacted date only moves forward;
- country, location, status, score and next follow-up are replaced by the file's value, except that a status of
  "Not contacted" in the file never undoes a status that is already saved.

People who aren't in any processed file yet are saved too, so they show up when a later export contains them.
Problems are counted per row; a bad value in one cell skips that cell, not the row. Messages never quote cell values.
"""

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.modules.connections.models import Connection
from app.modules.connections.normalize import normalize_profile_url, parse_date, slash_order
from app.modules.contacts import facts, sync
from app.modules.contacts.facts import NewFact
from app.modules.people.models import DEFAULT_STATUS, STATUS_KEYS, STATUS_LABELS, Person
from app.modules.people.schemas import (
    MAX_COUNTRY,
    MAX_LOCATION,
    ImportResultOut,
    clean_notes,
    clean_tags,
    one_line,
)
from app.modules.uploads.reader import (
    DELIMITERS,
    HEADER_SCAN_ROWS,
    FileProblem,
    _records,
    check_extension,
    decode,
)
from app.modules.uploads.schema import normalize_header

# Column headers accepted for each field (case, spaces and punctuation ignored).
COLUMNS: dict[str, tuple[str, ...]] = {
    "profile_url": (
        "Profile URL", "URL", "LinkedIn URL", "LinkedIn Profile", "LinkedIn", "Profile", "Profile Link",
        "profile_url", "linkedin_url", "Profile Key",
    ),
    "country": ("Country", "Verified Location", "Verified Country", "Location Country"),
    "location": ("Location", "City", "Region"),
    "status": ("Status", "Outreach Status", "Contact Status"),
    "score": ("Score", "Priority Score", "Priority", "Rating"),
    "tags": ("Tags", "Tag", "Labels", "Lists"),
    "notes": ("Notes", "Note", "Comments"),
    "next_follow_up": ("Next Follow-up", "Next Follow Up", "Follow-up On", "Follow Up On", "Follow-up Date",
                       "Follow Up Date", "Follow-up"),
    "last_contacted_on": ("Last Contacted", "Last Contacted On", "Contacted On", "Sent At", "Sent At (PKT)",
                          "Last Message"),
}  # fmt: skip
_HEADER_TO_FIELD = {normalize_header(alias): key for key, aliases in COLUMNS.items() for alias in aliases}

# Status words people use, mapped to ConnectIQ's statuses. Anything else is reported, not guessed.
STATUS_WORDS: dict[str, str] = {
    **{normalize_header(k): k for k in STATUS_KEYS},
    **{normalize_header(label): k for k, label in STATUS_LABELS.items()},
    **{
        normalize_header(word): key
        for key, words in {
            "not_contacted": ("new", "none", "not yet"),
            "to_contact": ("todo", "to do", "planned", "queued", "next", "on hold", "later"),
            "contacted": ("sent", "messaged", "emailed", "already contacted", "waiting", "awaiting reply",
                          "pending", "invited"),
            "replied": ("responded", "answered", "reply"),
            "in_conversation": ("active conversation", "conversation", "talking", "meeting booked", "interview"),
            "not_interested": ("declined", "rejected", "no"),
            "do_not_contact": ("dnc", "never contact", "excluded", "exclude", "blocked"),
        }.items()
        for word in words
    },
}  # fmt: skip
_EMPTY = {"", "-", "--", "n/a", "na", "none", "null", "unknown", "not shown", "?"}
_SCORE = re.compile(r"^\d{1,3}(\.\d+)?$")
_DATE_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T]")
_KEY_CHUNK = 5000


@dataclass
class Row:
    key: str
    country: str | None = None
    location: str | None = None
    status: str | None = None
    score: int | None = None
    tags: list[str] = field(default_factory=list)
    notes: str | None = None
    next_follow_up: date | None = None
    last_contacted_on: date | None = None


@dataclass
class Parsed:
    rows: list[Row]
    total: int
    skipped: int
    problems: dict[str, int]
    columns: list[str]
    ignored: list[str]


def _value(cell: str) -> str | None:
    text = " ".join(cell.split())
    return None if text.lower() in _EMPTY else text


def _date(value: str | None, order: str) -> date | None:
    if not value:
        return None
    prefix = _DATE_PREFIX.match(value)
    return parse_date(prefix.group(1) if prefix else value, order)


def _profile_key(value: str | None) -> str | None:
    if not value:
        return None
    if value.lower().startswith("in/"):  # a profile key, as ConnectIQ writes it
        value = "https://www.linkedin.com/" + value
    found = normalize_profile_url(value)
    return found.key if found else None


def _find_header(text: str) -> tuple[str, int, list[str]]:
    for delimiter in DELIMITERS:
        for index, record in enumerate(_records(text, delimiter)):
            if index >= HEADER_SCAN_ROWS:
                break
            fields = [_HEADER_TO_FIELD.get(normalize_header(c)) for c in record]
            if "profile_url" in fields and len({f for f in fields if f}) >= 2:
                return delimiter, index, record
    raise FileProblem(
        "people.no_header",
        "We couldn't find the column headers. The file needs a 'Profile URL' column and at least one of: "
        "Country, Location, Status, Score, Tags, Notes, Next Follow-up, Last Contacted.",
    )


def parse(data: bytes, filename: str | None) -> Parsed:
    s = get_settings()
    check_extension(filename)
    if len(data) > s.max_upload_bytes:
        raise FileProblem(
            "file.too_large", f"That file is larger than {s.max_upload_mb} MB, which is the limit."
        )
    text, _ = decode(data)
    delimiter, header_row, headers = _find_header(text)
    column_of: dict[str, int] = {}
    ignored: list[str] = []
    for index, header in enumerate(headers):
        key = _HEADER_TO_FIELD.get(normalize_header(header))
        if key is None or key in column_of:
            if header.strip():
                ignored.append(header.strip()[:100])
            continue
        column_of[key] = index

    records: list[list[str]] = []
    for index, record in enumerate(_records(text, delimiter)):
        if index <= header_row or not any(c.strip() for c in record):
            continue
        records.append(record)
        if len(records) > s.max_rows:
            raise FileProblem("file.too_many_rows", f"The file has more than {s.max_rows:,} rows.")
    if not records:
        raise FileProblem("file.no_rows", "The file has a header row but no data rows.")

    def cell(record: list[str], key: str) -> str | None:
        col = column_of.get(key)
        return _value(record[col]) if col is not None and col < len(record) else None

    order = slash_order(
        [v for r in records for k in ("next_follow_up", "last_contacted_on") if (v := cell(r, k))]
    )
    problems: dict[str, int] = {}

    def problem(code: str) -> None:
        problems[code] = problems.get(code, 0) + 1

    by_key: dict[str, Row] = {}
    skipped = 0
    for record in records:
        raw_url = cell(record, "profile_url")
        key = _profile_key(raw_url)
        if key is None:
            skipped += 1
            problem("row.no_profile_url" if raw_url is None else "row.invalid_profile_url")
            continue
        row = by_key.get(key)
        if row is None:
            row = by_key[key] = Row(key)
        else:
            problem("row.repeated_person")  # later rows of the same person add to the earlier ones
        if country := cell(record, "country"):
            row.country = one_line(country, MAX_COUNTRY)
        if location := cell(record, "location"):
            row.location = one_line(location, MAX_LOCATION)
        if status := cell(record, "status"):
            found = STATUS_WORDS.get(normalize_header(status))
            if found:
                row.status = found
            else:
                problem("field.unknown_status")
        if score := cell(record, "score"):
            if _SCORE.match(score) and float(score) <= 100:
                row.score = round(float(score))
            else:
                problem("field.invalid_score")
        if tags := cell(record, "tags"):
            row.tags = clean_tags(row.tags + re.split(r"[;,|]", tags))
        if notes := cell(record, "notes"):
            joined = f"{row.notes}\n{notes}" if row.notes and notes not in row.notes else (row.notes or notes)
            row.notes = clean_notes(joined)
        for name in ("next_follow_up", "last_contacted_on"):
            if value := cell(record, name):
                parsed = _date(value, order)
                if parsed is None:
                    problem("field.invalid_date")
                elif name == "next_follow_up":
                    row.next_follow_up = parsed
                elif row.last_contacted_on is None or parsed > row.last_contacted_on:
                    row.last_contacted_on = parsed
    return Parsed(
        rows=list(by_key.values()),
        total=len(records),
        skipped=skipped,
        problems=problems,
        columns=[COLUMN_LABELS[k] for k in COLUMNS if k in column_of],
        ignored=ignored,
    )


COLUMN_LABELS = {
    "profile_url": "Profile URL",
    "country": "Country",
    "location": "Location",
    "status": "Status",
    "score": "Score",
    "tags": "Tags",
    "notes": "Notes",
    "next_follow_up": "Next follow-up",
    "last_contacted_on": "Last contacted",
}


def _merge(person: Person, row: Row) -> bool:
    """Apply one imported row to a saved record. Returns whether anything changed."""
    before = (
        person.country, person.location, person.status, person.score, list(person.tags), person.notes,
        person.next_follow_up, person.last_contacted_on,
    )  # fmt: skip
    if row.country:
        person.country = row.country
    if row.location:
        person.location = row.location
    if row.status and row.status != DEFAULT_STATUS:
        person.status = row.status  # "Not contacted" in a file never undoes a status you have saved
    if row.score is not None:
        person.score = row.score
    if row.tags:
        person.tags = clean_tags(list(person.tags) + row.tags)
    if row.notes and (not person.notes or row.notes not in person.notes):
        person.notes = clean_notes(f"{person.notes}\n{row.notes}" if person.notes else row.notes)
    if row.next_follow_up:
        person.next_follow_up = row.next_follow_up
    if row.last_contacted_on and (
        person.last_contacted_on is None or row.last_contacted_on > person.last_contacted_on
    ):
        person.last_contacted_on = row.last_contacted_on
    after = (
        person.country, person.location, person.status, person.score, list(person.tags), person.notes,
        person.next_follow_up, person.last_contacted_on,
    )  # fmt: skip
    return before != after


def _is_empty(row: Row) -> bool:
    """Nothing to save: only a profile URL (and perhaps "Not contacted", which is the default anyway)."""
    return (
        row.status in (None, DEFAULT_STATUS)
        and not (row.country or row.location or row.tags or row.notes)
        and row.score is None
        and row.next_follow_up is None
        and row.last_contacted_on is None
    )


def _chunks(keys: list[str]) -> Iterator[list[str]]:
    for start in range(0, len(keys), _KEY_CHUNK):
        yield keys[start : start + _KEY_CHUNK]


def _location_facts(db: Session, owner_id: uuid.UUID, located: list[tuple[uuid.UUID, Row]]) -> None:
    """A file's country and location become unverified facts about the contact (source: your file), so the
    contact shows them with provenance. They never outrank a value you entered or verified. The same value from a
    file again is not recorded twice."""
    pending: list[NewFact] = []
    for name, attr in (("country", "country"), ("city", "location")):
        have = facts.current_values(db, owner_id, [cid for cid, _ in located], name, "user_file")
        for cid, row in located:
            value = getattr(row, attr)
            if value and value.casefold() not in have.get(cid, set()):
                have.setdefault(cid, set()).add(value.casefold())
                pending.append(NewFact(cid, name, value, status="unverified", source="user_file"))
    if pending:
        facts.add(db, owner_id, pending)


def apply(db: Session, owner_id: uuid.UUID, parsed: Parsed) -> ImportResultOut:
    keys = [r.key for r in parsed.rows]
    saved: dict[str, Person] = {}
    known: set[str] = set()
    for chunk in _chunks(keys):
        for person in db.scalars(
            select(Person).where(Person.owner_id == owner_id, Person.profile_key.in_(chunk))
        ):
            saved[person.profile_key] = person
        known.update(
            db.scalars(
                select(Connection.profile_key)
                .where(Connection.owner_id == owner_id, Connection.profile_key.in_(chunk))
                .distinct()
            )
        )
    created = updated = unchanged = 0
    problems = dict(parsed.problems)
    wanted = [r for r in parsed.rows if not (saved.get(r.key) is None and _is_empty(r))]
    contact_ids = sync.ensure_for_keys(db, owner_id, [r.key for r in wanted], origin="details_import")
    located: list[tuple[uuid.UUID, Row]] = []
    for row in parsed.rows:
        existing = saved.get(row.key)
        if existing is None and _is_empty(row):
            problems["row.nothing_to_import"] = problems.get("row.nothing_to_import", 0) + 1
            continue  # no empty records for people the file says nothing about
        if row.country or row.location:
            located.append((contact_ids[row.key], row))
        if existing is None:
            person = Person(
                owner_id=owner_id,
                profile_key=row.key,
                contact_id=contact_ids[row.key],
                status=DEFAULT_STATUS,
                tags=[],
            )
            _merge(person, row)
            db.add(person)
            saved[row.key] = person  # a key repeated in the file updates the same record
            created += 1
        elif _merge(existing, row):
            updated += 1
        else:
            unchanged += 1
    db.flush()
    _location_facts(db, owner_id, located)
    return ImportResultOut(
        rows=parsed.total,
        created=created,
        updated=updated,
        unchanged=unchanged,
        skipped=parsed.skipped,
        in_your_files=len(known),
        problems=problems,
        columns=parsed.columns,
        ignored_columns=parsed.ignored,
    )

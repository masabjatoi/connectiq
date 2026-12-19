"""Reading a people CSV: columns, values and problems. No database."""

from datetime import date

import pytest

from app.modules.people import importer
from app.modules.people.models import Person
from app.modules.people.schemas import clean_tags
from app.modules.uploads.reader import FileProblem


def _csv(*lines: str) -> bytes:
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_reads_known_columns_by_any_common_name() -> None:
    parsed = importer.parse(
        _csv(
            "LinkedIn URL,Verified Location,Outreach Status,Priority Score,Tags,Notes,Follow-up on,Sent at (PKT),Message",
            "https://www.linkedin.com/in/Ada-Lovelace/,United Kingdom,Sent,62,top20; AI,Met at a meetup,"
            "2026-12-24,2026-12-19 01:26,hello",
        ),
        "people.csv",
    )
    assert parsed.total == 1 and parsed.skipped == 0 and parsed.problems == {}
    row = parsed.rows[0]
    assert row.key == "in/ada-lovelace"
    assert row.country == "United Kingdom"
    assert row.status == "contacted"
    assert row.score == 62
    assert row.tags == ["top20", "AI"]
    assert row.notes == "Met at a meetup"
    assert row.next_follow_up == date(2026, 12, 24)
    assert row.last_contacted_on == date(2026, 12, 19)
    assert "Message" in parsed.ignored
    assert parsed.columns[0] == "Profile URL"


def test_profile_keys_are_accepted_as_written_by_connectiq() -> None:
    parsed = importer.parse(_csv("profile_key,country", "in/grace-hopper,USA"), "x.csv")
    assert parsed.rows[0].key == "in/grace-hopper"


def test_bad_cells_are_counted_and_skipped_not_the_row() -> None:
    parsed = importer.parse(
        _csv(
            "Profile URL,Status,Score,Next Follow-up,Country",
            "https://linkedin.com/in/ann,ghosted,500,someday,Pakistan",
            ",contacted,1,,",
            "https://example.com/not-linkedin,contacted,1,,",
            "https://linkedin.com/in/bob,Not shown,n/a,-,unknown",
        ),
        "x.csv",
    )
    assert parsed.total == 4 and parsed.skipped == 2
    assert parsed.problems == {
        "field.unknown_status": 1,
        "field.invalid_score": 1,
        "field.invalid_date": 1,
        "row.no_profile_url": 1,
        "row.invalid_profile_url": 1,
    }
    a, b = parsed.rows
    assert a.country == "Pakistan" and a.status is None and a.score is None
    assert (b.country, b.status, b.score, b.next_follow_up) == (
        None,
        None,
        None,
        None,
    )  # placeholders are empty


def test_repeated_people_are_combined() -> None:
    parsed = importer.parse(
        _csv(
            "URL,Notes,Tags,Last Contacted",
            "https://linkedin.com/in/ann,first,x,2026-12-01",
            "https://linkedin.com/in/ANN/,second,y,2026-11-01",
        ),
        "x.csv",
    )
    (row,) = parsed.rows
    assert row.notes == "first\nsecond"
    assert row.tags == ["x", "y"]
    assert row.last_contacted_on == date(2026, 12, 1)  # the later date wins
    assert parsed.problems == {"row.repeated_person": 1}


def test_a_file_without_a_profile_url_column_is_refused() -> None:
    with pytest.raises(FileProblem) as exc:
        importer.parse(_csv("Name,Country", "Ada,UK"), "x.csv")
    assert exc.value.code == "people.no_header"
    with pytest.raises(FileProblem):
        importer.parse(_csv("URL,Country"), "x.csv")
    with pytest.raises(FileProblem):
        importer.parse(_csv("URL,Country", "https://linkedin.com/in/ann,UK"), "x.xlsx")


def test_merge_adds_and_never_clears() -> None:
    person = Person(
        profile_key="in/a",
        country="Pakistan",
        status="replied",
        score=40,
        tags=["AI"],
        notes="Old note",
        last_contacted_on=date(2026, 12, 10),
    )
    row = importer.Row(
        key="in/a",
        status="not_contacted",  # never undoes a saved status
        tags=["ai", "Top 20"],
        notes="New note",
        last_contacted_on=date(2026, 12, 1),  # older: ignored
        next_follow_up=date(2026, 12, 24),
    )
    assert importer._merge(person, row)
    assert person.country == "Pakistan"
    assert person.status == "replied"
    assert person.score == 40
    assert person.tags == ["AI", "Top 20"]
    assert person.notes == "Old note\nNew note"
    assert person.last_contacted_on == date(2026, 12, 10)
    assert person.next_follow_up == date(2026, 12, 24)
    assert not importer._merge(person, row)  # importing the same file again changes nothing


def test_tags_are_unique_and_bounded() -> None:
    assert clean_tags([" a ", "A", "", "b" * 60]) == ["a", "b" * 40]
    assert len(clean_tags([str(i) for i in range(30)])) == 10

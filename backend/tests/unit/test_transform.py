from datetime import date

from app.modules.connections.transform import summarize, transform
from app.modules.uploads.reader import Record


def rec(n: int, **values: str) -> Record:
    return Record(n, values, False)


def test_valid_rows_skipped_rows_and_duplicates() -> None:
    records = [
        rec(
            5,
            first_name="Ada",
            last_name="Lovelace",
            profile_url="https://www.linkedin.com/in/ada",
            position="Founder",
            connected_on="02 Dec 2026",
        ),
        rec(6, first_name="", last_name="", profile_url="", connected_on="02 Dec 2026"),
        rec(
            7, first_name="Ada", last_name="L", profile_url="https://pk.linkedin.com/in/ADA/", position="CTO"
        ),
        rec(8, first_name="Ada", last_name="Lovelace", profile_url="https://www.linkedin.com/in/ada-2"),
    ]
    out = transform(records, "mdy")
    assert [r["row_number"] for r in out.rows] == [5, 8]  # names are never used to merge
    assert out.skipped == 1 and out.duplicates == 1 and out.processed == 4
    codes = {(i.row_number, i.code, i.duplicate_of_row) for i in out.issues}
    assert (6, "row.no_identity", None) in codes
    assert (7, "row.duplicate", 5) in codes
    first = out.rows[0]
    assert first["profile_key"] == "in/ada"
    assert first["connected_on"] == date(2026, 12, 2)
    assert first["categories"] == ["founder"]
    assert first["full_name"] == "Ada Lovelace"
    assert out.rows[1]["categories"] == ["unknown"]


def test_bad_fields_are_blanked_with_warnings_and_the_row_kept() -> None:
    records = [
        rec(5, first_name="Ada", profile_url="https://example.com/ada", email="nope", connected_on="someday")
    ]
    out = transform(records, "mdy")
    assert len(out.rows) == 1
    row = out.rows[0]
    assert row["profile_url"] is None and row["email"] is None and row["connected_on"] is None
    assert {i.code for i in out.issues} == {"field.invalid_url", "field.invalid_email", "field.invalid_date"}
    assert out.warning_rows == 1


def test_name_without_url_is_kept_with_a_warning() -> None:
    out = transform([rec(5, first_name="Ada", last_name="Lovelace")], "mdy")
    assert len(out.rows) == 1
    assert [i.code for i in out.issues] == ["field.missing_url"]


def test_progress_callback() -> None:
    seen: list[int] = []
    records = [
        rec(i, first_name=f"P{i}", profile_url=f"https://www.linkedin.com/in/p{i}") for i in range(1, 11)
    ]
    transform(records, "mdy", seen.append, progress_every=4)
    assert seen == [4, 8]


def test_summary_counts() -> None:
    out = transform(
        [
            rec(
                1,
                first_name="A",
                profile_url="https://www.linkedin.com/in/a",
                position="Founder",
                email="a@x.io",
            ),
            rec(
                2,
                first_name="B",
                profile_url="https://www.linkedin.com/in/b",
                position="HR Manager",
                company="X",
            ),
        ],
        "mdy",
    )
    summary = summarize(out.rows)
    assert summary["categories"] == {"founder": 1, "hr_recruitment": 1}
    assert summary["with_email"] == 1
    assert summary["missing_company"] == 1
    assert summary["missing_position"] == 0

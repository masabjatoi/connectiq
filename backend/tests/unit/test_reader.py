from collections.abc import Callable

import pytest

from app.modules.uploads import reader
from tests.helpers import HEADER, SAMPLE_ROWS, make_csv, row


def test_finds_the_header_after_linkedin_note_lines() -> None:
    result = reader.inspect(make_csv(SAMPLE_ROWS), "Connections.csv")
    assert result.header_row == 3
    assert result.delimiter == ","
    assert result.encoding == "utf-8"
    assert set(result.column_map) == {
        "first_name",
        "last_name",
        "profile_url",
        "email",
        "company",
        "position",
        "connected_on",
    }
    assert result.data_rows == len(SAMPLE_ROWS)
    assert result.unknown_columns == []


def test_header_without_preamble_bom_and_crlf() -> None:
    data = b"\xef\xbb\xbf" + make_csv([row()], preamble=False).replace(b"\n", b"\r\n")
    result = reader.inspect(data, "x.CSV")
    assert result.header_row == 0
    assert result.data_rows == 1


def test_semicolon_delimiter_and_header_aliases() -> None:
    header = [
        "FirstName",
        "Surname",
        "LinkedIn URL",
        "E-mail",
        "Organisation",
        "Job Title",
        "Connection Date",
    ]
    data = make_csv([row()], preamble=False, header=header, delimiter=";")
    result = reader.inspect(data, "export.csv")
    assert result.delimiter == ";"
    assert result.column_map["company"] == 4
    assert result.column_map["position"] == 5


def test_windows_1252_is_accepted_and_flagged() -> None:
    data = make_csv([row(first="José")], preamble=False).decode().encode("cp1252")
    result = reader.inspect(data, "x.csv")
    assert result.encoding == "cp1252"
    assert "file.not_utf8" in result.warnings


def test_unknown_columns_are_reported_not_fatal() -> None:
    header = [*HEADER, "Notes", "Phone"]
    result = reader.inspect(make_csv([[*row(), "a", "b"]], header=header), "x.csv")
    assert result.unknown_columns == ["Notes", "Phone"]
    assert "file.unknown_columns" in result.warnings


@pytest.mark.parametrize(
    ("data", "name", "code"),
    [
        (b"", "x.csv", "file.empty"),
        (b"   \n\n", "x.csv", "file.empty"),
        (b"First Name\x00,Last", "x.csv", "file.not_text"),
        (b"just,some,values\n1,2,3\n", "x.csv", "file.no_header"),
        (make_csv([row()]), "x.xlsx", "file.unsupported_type"),
        (make_csv([row()]), "no-extension", "file.unsupported_type"),
        (make_csv([]), "x.csv", "file.no_rows"),
        (b'First Name,Last Name,URL\n"unclosed,quote\nb,c,d\n', "x.csv", "file.malformed"),
    ],
)
def test_invalid_files_are_refused_with_a_code(data: bytes, name: str, code: str) -> None:
    # An unclosed quote must not silently swallow the rest of the file into one cell.
    with pytest.raises(reader.FileProblem) as caught:
        reader.inspect(data, name)
    assert caught.value.code == code
    assert caught.value.status_code == 422


def test_missing_required_columns_names_them() -> None:
    data = b"First Name,Last Name,Company\nAda,Lovelace,X\n"
    with pytest.raises(reader.FileProblem) as caught:
        reader.inspect(data, "x.csv")
    assert caught.value.code == "file.missing_columns"
    assert caught.value.details["missing"] == ["profile_url"]
    assert "URL" in caught.value.message


def test_required_columns_are_configurable(settings_override: Callable[..., None]) -> None:
    settings_override(csv_required_columns=["first_name"])
    data = b"First Name,Last Name,Company\nAda,Lovelace,X\n"
    assert reader.inspect(data, "x.csv").data_rows == 1


def test_row_column_and_size_limits(settings_override: Callable[..., None]) -> None:
    settings_override(max_rows=2)
    with pytest.raises(reader.FileProblem) as caught:
        reader.inspect(make_csv([row(), row(), row()]), "x.csv")
    assert caught.value.code == "file.too_many_rows"

    settings_override(max_rows=100, max_columns=5)
    with pytest.raises(reader.FileProblem) as caught:
        reader.inspect(make_csv([row()]), "x.csv")
    assert caught.value.code == "file.too_many_columns"

    settings_override(max_columns=60, max_upload_mb=0)
    with pytest.raises(reader.FileProblem) as caught:
        reader.inspect(make_csv([row()]), "x.csv")
    assert caught.value.code == "file.too_large"


def test_iter_records_numbers_rows_as_in_the_file_and_skips_blank_lines() -> None:
    data = make_csv(
        [row(first="A"), ["", "", "", "", "", "", ""], row(first="B"), [*row(first="C"), "extra"]]
    )
    inspection = reader.inspect(data, "x.csv")
    records = list(
        reader.iter_records(
            data,
            inspection.encoding,
            inspection.delimiter,
            inspection.header_row,
            inspection.column_map,
            len(inspection.headers),
        )
    )
    assert [r.row_number for r in records] == [5, 7, 8]
    assert [r.values["first_name"] for r in records] == ["A", "B", "C"]
    assert [r.extra_cells for r in records] == [False, False, True]


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("../../etc/passwd.csv", "passwd.csv"),
        ("C:\\Users\\me\\Connections.csv", "Connections.csv"),
        ("a\x00b\nc.csv", "abc.csv"),
        ("", "upload.csv"),
        (None, "upload.csv"),
        ("x" * 400 + ".csv", "x" * 255),
    ],
)
def test_display_names_never_carry_paths(given: str | None, expected: str) -> None:
    assert reader.safe_display_name(given) == expected

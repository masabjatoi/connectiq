from datetime import date

import pytest

from app.modules.connections.normalize import (
    clean_text,
    company_key,
    normalize_email,
    normalize_profile_url,
    parse_date,
    slash_order,
)


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("https://www.linkedin.com/in/ada-lovelace", "in/ada-lovelace"),
        ("https://www.linkedin.com/in/Ada-Lovelace/", "in/ada-lovelace"),
        ("http://pk.linkedin.com/in/ada-lovelace?trk=abc#x", "in/ada-lovelace"),
        ("linkedin.com/in/ada-lovelace", "in/ada-lovelace"),
        ("https://www.linkedin.com/in/m%C3%BCller-hans", "in/müller-hans"),
        ("  https://www.linkedin.com/in/ada-lovelace/details/experience/  ", "in/ada-lovelace"),
    ],
)
def test_profile_urls_normalize_to_one_key(raw: str, key: str) -> None:
    result = normalize_profile_url(raw)
    assert result is not None
    assert result.key == key
    assert result.url.startswith("https://www.linkedin.com/in/")


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "not a url",
        "https://www.linkedin.com/company/acme",
        "https://example.com/in/ada",
        "javascript:alert(1)",
        "https://evil-linkedin.com/in/ada",
        "https://www.linkedin.com/in/",
        "ftp://www.linkedin.com/in/ada",
    ],
)
def test_non_profile_urls_are_rejected(raw: str | None) -> None:
    assert normalize_profile_url(raw) is None


def test_display_url_is_percent_encoded() -> None:
    result = normalize_profile_url("https://www.linkedin.com/in/müller hans")
    assert result is None or " " not in result.url


@pytest.mark.parametrize(
    ("raw", "order", "expected"),
    [
        ("02 Dec 2026", "mdy", date(2026, 12, 2)),
        ("2 December 2026", "mdy", date(2026, 12, 2)),
        ("2026-12-02", "mdy", date(2026, 12, 2)),
        ("Dec 2, 2026", "mdy", date(2026, 12, 2)),
        ("12/02/2026", "mdy", date(2026, 12, 2)),
        ("02/12/2026", "dmy", date(2026, 12, 2)),
        ("31/02/2026", "dmy", None),
        ("someday", "mdy", None),
        ("", "mdy", None),
    ],
)
def test_dates(raw: str, order: str, expected: date | None) -> None:
    assert parse_date(raw, order) == expected


def test_slash_order_is_detected_per_file() -> None:
    assert slash_order(["01/02/2026", "13/02/2026"]) == "dmy"
    assert slash_order(["01/02/2026", "12/31/2026"]) == "mdy"
    assert slash_order(["02 Dec 2026"]) == "mdy"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(" Ada@Example.COM ", "ada@example.com"), ("not-an-email", None), ("", None), ("a@b", None)],
)
def test_emails(raw: str, expected: str | None) -> None:
    assert normalize_email(raw) == expected


def test_clean_text_trims_collapses_and_drops_control_characters() -> None:
    assert clean_text("  Ada \t  Lovelace\u0007 ") == "Ada Lovelace"
    assert clean_text("   ") is None
    assert clean_text("é") == "é"  # NFC
    assert len(clean_text("x" * 1000) or "") == 500


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Acme", "acme"),
        ("Acme Inc.", "acme"),
        ("ACME (Pvt) Ltd", "acme"),
        ("Acme Private Limited", "acme"),
        ("Acme SMC-Private Limited", "acme"),
        ("Acme, LLC", "acme"),
        ("Acme Ltd Pakistan", "acme ltd pakistan"),  # only trailing legal words are dropped
        ("Acme, L.L.C.", "acme"),
        ("A B C Consulting", "abc consulting"),
        ("Société Générale S.A.", "societe generale"),
        ("Systems Limited", "systems"),
        ("Limited", "limited"),  # never emptied
        ("Johnson & Johnson", "johnson and johnson"),
        ("  ", None),
        (None, None),
    ],
)
def test_company_key(value: str | None, expected: str | None) -> None:
    assert company_key(value) == expected

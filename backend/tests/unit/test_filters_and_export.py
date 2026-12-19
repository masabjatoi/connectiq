import uuid
from datetime import date

import pytest
from pydantic import ValidationError

from app.modules.connections import export
from app.modules.connections.filters import ConnectionFilters, escape_like
from app.modules.connections.models import Connection


def test_filters_accept_known_values_and_tidy_text() -> None:
    f = ConnectionFilters(categories=["founder", "founder", "hr_recruitment"], q="  ada   love ", company=" ")
    assert f.categories == ["founder", "hr_recruitment"]
    assert f.q == "ada love"
    assert f.company is None


def test_filters_refuse_unknown_categories_and_reversed_dates() -> None:
    with pytest.raises(ValidationError):
        ConnectionFilters(categories=["astronaut"])
    with pytest.raises(ValidationError):
        ConnectionFilters(connected_from=date(2026, 2, 1), connected_to=date(2026, 1, 1))
    with pytest.raises(ValidationError):
        ConnectionFilters(missing=["password"])  # type: ignore[list-item]


def test_people_filters_are_checked_and_tidied() -> None:
    f = ConnectionFilters(status=["replied", "replied"], country=["  United   States ", ""], tags=["AI"])
    assert f.status == ["replied"]
    assert f.country == ["United States"]
    assert f.uses_people
    assert not ConnectionFilters().uses_people
    assert ConnectionFilters(has_notes=False).uses_people
    with pytest.raises(ValidationError):
        ConnectionFilters(status=["ghosted"])


def test_like_patterns_are_escaped() -> None:
    assert escape_like("50%_off\\") == "50\\%\\_off\\\\"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('=HYPERLINK("x")', '\'=HYPERLINK("x")'),
        ("+92 300", "'+92 300"),
        ("-1", "'-1"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\tx", "'\tx"),
        ("Ada", "Ada"),
        (None, ""),
        (5, "5"),
    ],
)
def test_export_cells_are_formula_safe(value: object, expected: str) -> None:
    assert export.safe_cell(value) == expected


def test_export_rows() -> None:
    c = Connection(
        id=uuid.uuid4(),
        first_name="=Ada",
        last_name="Lovelace",
        profile_url="https://www.linkedin.com/in/ada",
        email=None,
        company="X, Inc",
        position="Founder",
        connected_on=date(2026, 12, 2),
        categories=["founder", "c_level"],
        seniority="executive",
    )
    lines = list(export.rows([c]))
    assert lines[0].startswith("﻿First Name,Last Name,Profile URL")
    assert (
        lines[1]
        == '\'=Ada,Lovelace,https://www.linkedin.com/in/ada,,"X, Inc",Founder,2026-12-02,Founder; C-level & Board,VP / C-level / Founder,,,Not contacted,,,,,\r\n'
    )


def test_export_rows_carry_saved_details_formula_safe() -> None:
    from app.modules.people.models import Person

    c = Connection(
        id=uuid.uuid4(),
        first_name="Ada",
        last_name="Lovelace",
        profile_url="https://www.linkedin.com/in/ada",
        profile_key="in/ada",
        categories=["founder"],
        seniority="executive",
    )
    p = Person(
        profile_key="in/ada",
        country="Pakistan",
        location="Lahore",
        status="replied",
        score=80,
        tags=["Top 20", "AI"],
        notes="=cmd|' /C calc'!A0\nsecond line",
        next_follow_up=date(2026, 12, 24),
        last_contacted_on=date(2026, 12, 19),
    )
    lines = list(export.rows([c], people={"in/ada": p}))
    assert lines[1].endswith(
        "Pakistan,Lahore,Replied,80,Top 20; AI,2026-12-24,2026-12-19,\"'=cmd|' /C calc'!A0\nsecond line\"\r\n"
    )

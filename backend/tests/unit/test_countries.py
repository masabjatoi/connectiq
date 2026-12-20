"""The country list and its normalization: every ISO 3166-1 country, one standard name each."""

import pytest

from app.core import countries
from app.modules.enrichment import geo
from app.modules.search.service import place_intent


def test_the_list_is_complete_and_unique() -> None:
    every = countries.all_countries()
    assert len(every) == 249
    assert (
        len({c.code for c in every}) == len({c.alpha3 for c in every}) == len({c.name for c in every}) == 249
    )
    assert [c.name for c in every] == sorted((c.name for c in every), key=lambda n: countries._fold(n))


@pytest.mark.parametrize(
    "value",
    ["Pakistan", "pakistan", " PAKISTAN ", "PK", "pk", "PAK", "Islamic Republic of Pakistan"],
)
def test_pakistan_in_any_form(value: str) -> None:
    assert countries.normalize(value) == "Pakistan"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("UK", "United Kingdom"),
        ("GB", "United Kingdom"),
        ("England", "United Kingdom"),
        ("USA", "United States"),
        ("U.S.", "United States"),
        ("United States of America", "United States"),
        ("UAE", "United Arab Emirates"),
        ("KSA", "Saudi Arabia"),
        ("Türkiye", "Turkey"),
        ("Turkiye", "Turkey"),
        ("Côte d’Ivoire", "Ivory Coast"),
        ("Czechia", "Czech Republic"),
        ("Korea, Republic of", "South Korea"),
        ("Viet Nam", "Vietnam"),
        ("Russian Federation", "Russia"),
        ("DEU", "Germany"),
    ],
)
def test_aliases_and_codes(value: str, expected: str) -> None:
    assert countries.normalize(value) == expected


@pytest.mark.parametrize("value", [None, "", "  ", "Lahore", "Narnia", "Acme Inc", "Remote", "Earth"])
def test_anything_else_is_not_a_country(value: str | None) -> None:
    assert countries.normalize(value) is None


def test_provider_codes_and_the_older_helpers_use_the_full_list() -> None:
    assert geo.from_iso2("pk") == "Pakistan"
    assert geo.from_iso2("UK") == "United Kingdom"
    assert geo.from_iso2("BT") == "Bhutan"
    assert geo.from_iso2("ZZ") is None
    assert geo.canonical("PAK") == "Pakistan"
    assert geo.canonical("Islamic Republic of Pakistan") == "Pakistan"
    assert geo.is_country("Montenegro") and not geo.is_country("Lahore")
    assert set(geo.KNOWN) >= countries.NAMES


@pytest.mark.parametrize(
    ("q", "country", "people_only", "role"),
    [
        ("people from Pakistan", "Pakistan", True, []),
        ("Show me people from Pakistan", "Pakistan", True, []),
        ("contacts in PK", "Pakistan", True, []),
        ("who are my connections in UAE", "United Arab Emirates", True, []),
        ("find recruiters in Pakistan", "Pakistan", True, ["recruiter"]),
        ("software engineers based in Germany", "Germany", True, ["software", "engineer"]),
        ("Pakistan", "Pakistan", False, []),
        ("UK", "United Kingdom", False, []),
    ],
)
def test_country_questions(q: str, country: str, people_only: bool, role: list[str]) -> None:
    place = place_intent(q)
    assert place is not None
    assert (place.country, place.people_only, place.role) == (country, people_only, role)


@pytest.mark.parametrize(
    "q", ["AI", "IT", "ML", "people analytics", "people in Lahore", "Pakistan Telecom", "LinkedIn", "PAK"]
)
def test_words_that_are_not_country_questions(q: str) -> None:
    assert place_intent(q) is None

"""Countries and cities named in job titles and company names."""

import pytest

from app.modules.enrichment import geo


@pytest.mark.parametrize(
    ("text", "country", "city"),
    [
        ("Backend Engineer, Lahore", "Pakistan", "Lahore"),
        ("Talent Acquisition | Karachi, Pakistan", "Pakistan", "Karachi"),
        ("Sales Manager - UAE", "United Arab Emirates", None),
        ("Product Lead @ Careem (Dubai)", "United Arab Emirates", "Dubai"),
        ("Data Engineer, KSA", "Saudi Arabia", None),
        ("Software Engineer at Telenor Pakistan", "Pakistan", None),
        ("Recruiter, New York", "United States", "New York"),
        ("Engineer (UK & Ireland)", None, None),  # two countries: no answer
        ("Country Manager Pakistan & UAE", None, None),
        ("Join us to build things", None, None),  # "us" is not the US
        ("Senior Engineer", None, None),
        ("Head of Sales, New Mexico", None, None),  # not Mexico, and Mexico isn't matched as a word
        ("Jordan Smith's assistant", None, None),  # a first name, not the country
        ("Business Analyst, Hyderabad", None, None),  # a city in two countries
        ("Woman in Tech ambassador", None, None),  # "Oman" only as a whole word
        ("", None, None),
        (None, None, None),
    ],
)
def test_find(text: str | None, country: str | None, city: str | None) -> None:
    place = geo.find(text)
    assert (place.country if place else None) == country
    assert (place.city if place else None) == city


def test_city_and_its_country_are_one_answer() -> None:
    place = geo.find("Engineer, Lahore, Pakistan")
    assert place is not None and (place.country, place.city) == ("Pakistan", "Lahore")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("UAE", "United Arab Emirates"),
        ("uk", "United Kingdom"),
        (" usa ", "United States"),
        ("Pakistan", "Pakistan"),
        ("pakistan", "Pakistan"),
        ("Dubai", "United Arab Emirates"),
        ("Atlantis", "Atlantis"),
        ("", None),
        (None, None),
    ],
)
def test_canonical(value: str | None, expected: str | None) -> None:
    assert geo.canonical(value) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Lahore District", "Lahore"),
        ("Lahore", "Lahore"),
        ("Islāmābād", "Islamabad"),
        ("Islamabad Capital Territory", "Islamabad"),
        ("Karāchi", "Karachi"),
        ("Karachi Division", "Karachi"),
        ("Karachi Central District", "Karachi"),
        ("Lahore, Punjab, Pakistan", "Lahore"),
        ("Greater London", "London"),
        ("Riyadh Region", "Riyadh"),
        ("Miānwāli", "Mianwali"),
        ("São Paulo", "São Paulo"),
        ("Punjab", None),
        ("Pakistan", None),
        ("", None),
        (None, None),
    ],
)
def test_standard_city(raw: str | None, expected: str | None) -> None:
    assert geo.standard_city(raw) == expected

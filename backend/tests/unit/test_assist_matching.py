"""Deciding whether a web result is about a contact: names, companies and the cases that mixed people up."""

import pytest

from app.modules.assist import matching
from app.modules.assist.matching import classify, company_terms, name_tokens


def test_name_tokens_drop_titles_credentials_and_initials() -> None:
    assert name_tokens("Dr. Sara  Ahmed, PMP") == ["sara", "ahmed"]
    assert name_tokens("Engr. Muhammad A. Khan") == ["muhammad", "khan"]
    assert name_tokens("José Núñez") == ["jose", "nunez"]
    assert name_tokens("") == [] and name_tokens(None) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Sara Ahmed joined Acme", True),
        ("AHMED, Sara: profile", True),
        ("Sara K. Ahmed, CTO", True),
        ("Sara Ahmedova", False),  # a longer word is another name
        ("Sara Smith and Omar Ahmed", False),  # two different people on one page
        ("Sara Ahmed's company", True),
        ("Sara alone", False),
    ],
)
def test_mentions_person(text: str, expected: bool) -> None:
    assert matching.mentions_person(matching.fold(text), ["sara", "ahmed"]) is expected


def test_company_terms() -> None:
    assert company_terms("Code Ninety (Pvt) Ltd") == matching.Company("code ninety", "codeninety")
    for generic in ("Self-employed", "Confidential", "Freelance", "Stealth Mode", "", None, "AB"):
        assert company_terms(generic) is None, generic


ACME = company_terms("Acme Robotics Inc.")
TOKENS = name_tokens("Sara Ahmed")


def test_classify_needs_name_and_company() -> None:
    assert classify("Sara Ahmed - Acme Robotics", "https://x.example", "", TOKENS, ACME) == "person"
    assert (
        classify("Team", "https://acmerobotics.example/team", "Sara Ahmed leads sales.", TOKENS, ACME)
        == "person"
    )
    assert (
        classify("Sara Ahmed | Globex", "https://g.example", "Sara Ahmed at Globex", TOKENS, ACME)
        == "name_only"
    )
    assert classify("Acme Robotics news", "https://n.example", "Acme hires a CTO", TOKENS, ACME) is None
    # "Acme" alone is not "Acme Robotics", and a company word inside another word doesn't count.
    assert classify("Sara Ahmed", "https://y.example", "works at Acme Foods", TOKENS, ACME) == "name_only"
    assert classify("Sara Ahmed", "https://y.example", "acmerobotic stuff", TOKENS, ACME) == "name_only"


def test_own_profile_page_is_confirmed_even_without_the_company() -> None:
    profile = "https://www.linkedin.com/in/sara-ahmed-123"
    assert (
        classify("Profile", "https://pk.linkedin.com/in/sara-ahmed-123/", "", TOKENS, None, profile)
        == "person"
    )
    assert (
        classify("Sara Ahmed", "https://www.linkedin.com/in/sara-ahmed-9/", "", TOKENS, None, profile)
        == "name_only"
    )


def test_company_pages() -> None:
    assert ACME is not None
    assert matching.about_company("About us", "https://acmerobotics.example", "", ACME)
    assert not matching.about_company("Acme Foods", "https://acmefoods.example", "", ACME)


def test_site() -> None:
    assert matching.site("https://www.Gamma.example/team?x=1") == "gamma.example"
    assert matching.site("https://blog.gamma.example") == "blog.gamma.example"
    assert matching.site("not a url") == ""

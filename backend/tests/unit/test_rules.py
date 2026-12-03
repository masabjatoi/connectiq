import pytest

from app.modules.connections.rules import CATEGORY_KEYS, CATEGORY_LABELS, classify


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        ("Co-Founder & CEO", {"founder", "c_level"}),
        ("CTO", {"c_level", "technology"}),
        ("Founder @ AI Labs", {"founder"}),  # the company name after @ is never classified
        ("Senior Software Engineer at Google Cloud", {"technology"}),
        ("Account Executive", {"sales_bd"}),
        ("Executive Assistant to the CEO", {"operations"}),
        ("Ex-CEO | Product Lead", {"product_design"}),
        ("Former Founder, now Recruiter", {"hr_recruitment"}),
        ("Talent Acquisition Specialist", {"hr_recruitment"}),
        ("Head of People & Culture", {"hr_recruitment"}),
        ("HR Business Partner", {"hr_recruitment"}),
        ("Sr. TA Partner", {"hr_recruitment"}),
        ("Aspiring Data Scientist", {"technology", "student"}),
        ("Sales Engineer", {"sales_bd", "technology"}),
        ("UI/UX Designer", {"product_design"}),
        ("Chairman", {"c_level"}),
        ("Product Owner", {"product_design"}),
        ("Global Processing Owner-HR", {"hr_recruitment"}),
        ("Owner", {"founder"}),
        ("Owner & CEO", {"founder", "c_level"}),
        ("Business Owner", {"founder"}),
        ("Chartered Accountant", {"finance"}),
        ("Lecturer in Computer Science", {"education_research"}),
        ("Making it happen", {"other"}),
        ("Manager", {"other"}),
        ("Vice President", {"other"}),
        ("", {"unknown"}),
        (None, {"unknown"}),
        ("   ", {"unknown"}),
    ],
)
def test_classification(position: str | None, expected: set[str]) -> None:
    assert set(classify(position).categories) == expected


def test_results_are_in_category_order_and_explain_matches() -> None:
    result = classify("CTO and Co-Founder")
    assert list(result.categories) == [k for k in CATEGORY_KEYS if k in result.categories]
    assert result.matched["founder"] in ("founder", "co founder")
    assert result.matched["c_level"] == "cto"


def test_every_category_has_a_label() -> None:
    assert set(CATEGORY_LABELS) == set(CATEGORY_KEYS)

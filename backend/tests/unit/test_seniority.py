import pytest

from app.modules.connections.rules import SENIORITY_KEYS, SENIORITY_LABELS, classify, seniority


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        (None, "unknown"),
        ("   ", "unknown"),
        ("Founder", "executive"),
        ("Co-Founder & CEO", "executive"),
        ("Chief Technology Officer", "executive"),
        ("Managing Director", "executive"),
        ("Vice President of Engineering", "executive"),
        ("VP Sales", "executive"),
        ("Managing Partner", "executive"),
        ("Partner", "executive"),
        ("Owner", "executive"),
        ("Board Member", "executive"),
        ("Executive Assistant to the CEO", "mid"),  # not C-level, not senior
        ("Assistant Vice President", "senior"),
        ("AVP, Head HRD - Americas", "director"),  # "head" outranks the AVP title
        ("Associate Vice President - AI & Data", "senior"),
        ("Head of Human Resources", "director"),
        ("Director of Engineering", "director"),
        ("General Manager", "director"),
        ("Headhunter", "mid"),  # "head" as part of a word doesn't count
        ("Associate Director", "senior"),
        ("Senior Software Engineer", "senior"),
        ("Sr. Data Analyst", "senior"),
        ("HR Manager", "senior"),
        ("Technical Lead", "senior"),
        ("Principal Engineer", "senior"),
        ("Assistant Manager HR", "mid"),
        ("Lead Generation Specialist", "mid"),
        ("Software Engineer", "mid"),
        ("Human Resources Executive", "mid"),
        ("Account Executive", "mid"),
        ("Junior Data Analyst", "entry"),
        ("Associate Software Engineer", "entry"),
        ("Data Science Intern", "entry"),
        ("Student", "entry"),
        ("Aspiring Data Scientist", "entry"),
        ("Ex-CEO | Software Engineer", "mid"),  # past roles are ignored
        ("Senior Engineer at Head Office Ltd", "senior"),  # the company name is never read
        ("Intern | Senior Associate", "senior"),  # the highest current role wins
    ],
)
def test_seniority(position: str | None, expected: str) -> None:
    assert seniority(position) == expected


def test_passing_categories_gives_the_same_answer() -> None:
    for title in ("Founder & CEO", "HR Manager", "Data Science Intern", "Software Engineer"):
        assert seniority(title, classify(title).categories) == seniority(title)


def test_every_level_has_a_label() -> None:
    assert set(SENIORITY_KEYS) == set(SENIORITY_LABELS)
    assert SENIORITY_KEYS[0] == "executive" and SENIORITY_KEYS[-1] == "unknown"

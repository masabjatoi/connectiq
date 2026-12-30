"""The pure rules behind founder intelligence: titles, places, scores, messages and evidence checks."""

from datetime import date

import pytest

from app.modules.assist.search import WebResult
from app.modules.founders import agent, classify, messages, places
from app.modules.founders.scoring import FindingIn, IdeaIn, Inputs, Relationship, score

TODAY = date(2026, 12, 28)


@pytest.mark.parametrize(
    ("title", "status", "role"),
    [
        ("Founder & CEO", "claimed", "founder"),
        ("Co-Founder and CTO", "claimed", "co_founder"),
        ("Cofounder", "claimed", "co_founder"),
        ("Founder, Principal Engineer", "claimed", "technical_founder"),
        ("CEO | Former founder of Acme", "potential", "founder"),
        ("Ex-Founder of Acme, now Founder at Globex", "claimed", "founder"),
        ("Founding Partner", "potential", "founder"),
        ("Chief Executive Officer", "potential", "chief_executive"),
        ("Managing Director", "potential", "managing_director"),
        ("Business Owner", "potential", "owner"),
        ("Entrepreneur", "potential", "entrepreneur"),
    ],
)
def test_a_title_is_a_claim_never_proof(title: str, status: str, role: str) -> None:
    verdict = classify.from_title(title)
    assert verdict is not None and (verdict.status, verdict.role) == (status, role)


@pytest.mark.parametrize(
    "title",
    [
        None,
        " ",
        "Software Engineer",
        "Founder's Office",
        "Founders Associate",
        "Founding Engineer",
        "Executive Assistant to the CEO",
        "Chief of Staff to the Founder",
        "Product Owner",
        "Senior Data Owner",
        "Deputy Managing Director",
    ],
)
def test_other_peoples_jobs_are_not_founders(title: str | None) -> None:
    assert classify.from_title(title) is None


def test_companies_to_avoid_match_whole_names_only() -> None:
    avoid = ["Initech World", "Umbra Forward"]
    assert classify.avoided(avoid, "Founder", "Initech-World Pvt Ltd") == "Initech World"
    assert classify.avoided(avoid, "CTO at umbra forward", None) == "Umbra Forward"
    assert classify.avoided(avoid, "Initech Worldwide", "Forward Umbra") is None


def test_places() -> None:
    assert places.segment("Pakistan", "Lahore") == "pakistan"
    assert places.segment("United Kingdom", " London ") == "england"
    assert places.segment("United Kingdom", "Glasgow") == "uk_other"
    assert places.segment("United Kingdom", None) == "uk_unknown"  # never assumed to be English
    assert places.segment("Brazil", None) == "international"
    assert places.segment(None, "London") == "unknown"


STRONG = IdeaIn("technical", 3, 3, ("1", "2", "3"), both_gain=True, effort_hours=6)
FACTS = [
    FindingIn("1", "company", True),
    FindingIn("2", "product", True),
    FindingIn("3", "momentum", True, date(2026, 11, 1)),
]


def test_score_adds_up_and_explains_itself() -> None:
    s = score(Inputs("pakistan", "done", True, FACTS, [STRONG], Relationship(connected=True)), TODAY)
    assert s.total == sum(d["points"] for d in s.detail) == 20 + 15 + 20 + 10 + 10 + 10 + 3 + 1
    assert sum(d["max"] for d in s.detail) == 100
    assert all(d["why"] and d["points"] <= d["max"] for d in s.detail)
    assert s.tier == 1


def test_a_title_alone_earns_no_tier_and_almost_nothing() -> None:
    s = score(Inputs("pakistan", "none", relationship=Relationship(connected=True)), TODAY)
    assert s.tier is None and s.total == 11


def test_the_top_tier_needs_sourced_evidence() -> None:
    guess = IdeaIn("technical", 3, 3, (), both_gain=True, effort_hours=6)
    unproven = score(Inputs("pakistan", "done", True, FACTS, [guess], Relationship()), TODAY)
    assert unproven.tier != 1
    inferred = [FindingIn("1", "company", False)]
    assert score(Inputs("pakistan", "done", True, inferred, [STRONG], Relationship()), TODAY).tier != 1


def test_a_warm_relationship_cannot_hide_a_weak_opportunity() -> None:
    warm = Relationship(True, 5, 9, date(2026, 12, 20), True)
    s = score(Inputs("international", "done", relationship=warm), TODAY)
    assert s.relationship == 100 and s.opportunity < 10 and s.tier == 4


@pytest.mark.parametrize(
    "text",
    [
        "Hi, I am an AI engineer and I like your company.",
        "I'm a senior Python developer.",
        "I saw your profile and found it interesting.",
        "I am looking for opportunities.",
        "Are there any vacancies?",
        "I would love to connect and learn from you.",
        "Could we do a quick call?",
        "Can we schedule a meeting?",
        "Hope you're doing well!",
        "Sorry to bother you.",
        "Hi [name], one question.",
        "I\u2019m an AI engineer.",
        "I\u2019m intrigued by your group-buy model.",
        "I think AI could help scale it faster.",
    ],
)
def test_generic_messages_are_caught(text: str) -> None:
    assert messages.problems(text)


def test_a_specific_message_passes() -> None:
    text = (
        "Hi Sana, your returns page asks customers to email a photo and wait two days. Most of those photos could be "
        "sorted on arrival. Do your agents still read every one by hand?"
    )
    assert messages.problems(text, limit=300) == []
    assert messages.problems("x" * 301, limit=300) == ["Is longer than 300 characters."]


def test_the_agent_must_ask_something() -> None:
    plan = {"strategy": "public_first", "connection_note": "Hi Sana, your returns page has a two-day wait."}
    kept = agent.checked_plan({"plan": plan})
    assert kept is not None and kept.connection_note is None
    asks = {**plan, "connection_note": "Hi Sana, who reads the return photos during those two days?"}
    kept = agent.checked_plan({"plan": asks})
    assert kept is not None and kept.connection_note == asks["connection_note"]


PAGE = WebResult(
    "Returnly raises seed",
    "https://news.example/returnly",
    "Returnly, the Lahore returns platform, was founded by Sana Malik in 2024. It serves online shops.",
)


def test_quotes_must_be_on_the_page() -> None:
    assert agent.quoted("the Lahore returns platform", PAGE.snippet)
    assert agent.quoted("The Lahore  returns-platform!", PAGE.snippet)
    assert not agent.quoted("the Karachi returns platform", PAGE.snippet)
    assert not agent.quoted("shops", PAGE.snippet)  # too short to prove anything


def test_only_an_independent_page_confirms_a_founder() -> None:
    quote = "was founded by Sana Malik in 2024"
    assert agent.says_founder("Sana Malik", quote, PAGE)
    assert not agent.says_founder("Omar Malik", quote, PAGE)
    own = WebResult(PAGE.title, "https://pk.linkedin.com/in/sana", PAGE.snippet)
    assert not agent.says_founder("Sana Malik", quote, own)


def test_a_namesake_company_is_not_evidence() -> None:
    assert agent.about("Returnly (Pvt) Ltd", PAGE)
    assert not agent.about("Globex", PAGE)
    assert not agent.about("Ltd", PAGE)


def test_own_site_is_never_a_directory() -> None:
    results = [
        WebResult("", "https://www.crunchbase.com/organization/returnly", ""),
        WebResult("", "https://www.returnly.pk/about", ""),
    ]
    assert agent.own_site("Returnly", results, None) == "https://www.returnly.pk"
    assert agent.own_site("Returnly", results[:1], None) is None
    assert agent.own_site("Returnly", results, "https://known.example") == "https://known.example"

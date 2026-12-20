"""Country detection and company research, with provenance. Real PostgreSQL, made-up people and companies."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import get_engine, unit_of_work
from app.modules.assist.provider import AssistUnavailableError, Reply, set_provider_for_tests
from app.modules.assist.search import WebResult, set_search_for_tests
from app.modules.contacts import facts
from app.modules.contacts.models import ContactFact
from app.modules.enrichment import countries, research, service
from app.modules.usage.models import UsageEvent
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row
from tests.integration.test_contacts import _by_name

API = "/api/v1"


class Model:
    """Answers each call with the next scripted reply (or a function of the messages); keeps what it was sent."""

    name = "Fake"
    model = "fake-1"

    def __init__(self, replies: list[Any]) -> None:
        self.replies = replies
        self.seen: list[list[dict[str, Any]]] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        self.seen.append(messages)
        nxt = self.replies.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        content = nxt(messages) if callable(nxt) else nxt
        return Reply(
            content=content if isinstance(content, str) else json.dumps(content),
            input_tokens=100,
            output_tokens=40,
        )


class Web:
    def __init__(self, results: list[WebResult]) -> None:
        self.results = results
        self.queries: list[str] = []

    def search(self, query: str, max_results: int) -> list[WebResult]:
        self.queries.append(query)
        return self.results[:max_results]


@pytest.fixture(autouse=True)
def _no_providers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    set_provider_for_tests(lambda: None)
    set_search_for_tests(lambda: None)
    monkeypatch.setattr(research, "pause", lambda seconds: None)
    yield
    set_provider_for_tests(None)
    set_search_for_tests(None)


def use(model: Model | None, web: Web | None = None) -> None:
    set_provider_for_tests(lambda: model)
    set_search_for_tests(lambda: web)


ROWS = [
    row("Lena", "Lahore", "lena-l", "", "Globex", "Backend Engineer, Lahore"),
    row("Dan", "Dubai", "dan-d", "", "Globex", "Product Lead (Dubai)"),
    row("Tara", "Telenor", "tara-t", "", "Telenor Pakistan", "Software Engineer"),
    row("Mia", "Mixed", "mia-m", "", "Initech", "Country Manager Pakistan & UAE"),
    row("Ned", "None", "ned-n", "", "Initech", "Engineer"),
    row("Sam", "Solo", "sam-s", "", "Self-employed", "Consultant"),
]


def _companies(client: TestClient) -> dict[str, dict[str, Any]]:
    r = client.get(f"{API}/companies", params={"page_size": 100})
    assert r.status_code == 200, r.text
    return {c["name"]: c for c in r.json()["items"]}


def _run_all(run_id: str) -> None:
    while service.process_batch(uuid.UUID(run_id)):
        pass


# --- Country detection -------------------------------------------------------------------------------------------


def test_titles_never_set_a_persons_country_but_company_names_set_hq(user_client: TestClient) -> None:
    completed_job(user_client, ROWS)
    people = _by_name(user_client)
    # "Backend Engineer, Lahore" is not proof of where Lena is: countries come from sources, never from titles.
    for name in ("Lena Lahore", "Dan Dubai", "Tara Telenor", "Mia Mixed", "Ned None"):
        assert (people[name]["country"], people[name]["city"]) == (None, None), name
        assert people[name]["field_status"]["country"] == "unknown", name
    # A company named after a country says where the company is (an inferred headquarters), not where Tara lives.
    assert _companies(user_client)["Telenor Pakistan"]["hq_country"] == "Pakistan"

    again = user_client.post(f"{API}/enrichment/detect-countries")
    assert again.status_code == 200, again.text
    assert again.json()["people_found"] == 0 and again.json()["people_added"] == 0


def test_old_title_guesses_are_retired_and_your_value_kept(user_client: TestClient) -> None:
    completed_job(user_client, ROWS)
    owner = uuid.UUID(user_client.get(f"{API}/auth/me").json()["id"])
    people = _by_name(user_client)
    lena, dan = people["Lena Lahore"], people["Dan Dubai"]
    # As an earlier version of the rule left them: guessed countries and a city.
    with unit_of_work() as db:
        facts.add(
            db,
            owner,
            [
                facts.NewFact(
                    contact_id=uuid.UUID(c["id"]),
                    field=f,
                    value=v,
                    status="inferred",
                    source="inference",
                    note="Job title mentions it",
                    actor=countries.ACTOR,
                )
                for c, f, v in [
                    (lena, "country", "Pakistan"),
                    (lena, "city", "Lahore"),
                    (dan, "country", "United Arab Emirates"),
                ]
            ],
        )
    mine = user_client.post(f"{API}/contacts/{dan['id']}/facts", json={"field": "country", "value": "Oman"})
    assert mine.status_code == 201, mine.text
    assert _by_name(user_client)["Lena Lahore"]["field_status"]["country"] == "inferred"

    r = user_client.post(f"{API}/enrichment/detect-countries").json()
    assert r["people_removed"] == 2
    people = _by_name(user_client)
    assert (people["Lena Lahore"]["country"], people["Lena Lahore"]["city"]) == (None, None)
    assert people["Lena Lahore"]["field_status"]["country"] == "unknown"
    assert people["Dan Dubai"]["country"] == "Oman"  # your value is untouched
    # The guess stays in history, retired, never deleted.
    with unit_of_work() as db:
        kept = db.scalar(
            select(func.count())
            .select_from(ContactFact)
            .where(ContactFact.actor == countries.ACTOR, ContactFact.superseded_at.is_not(None))
        )
    assert kept == 3


# --- Company research --------------------------------------------------------------------------------------------


def _classify_reply(messages: list[dict[str, Any]]) -> dict[str, Any]:
    names = [line.split(". ", 1)[1] for line in messages[-1]["content"].splitlines()]
    known = {
        "Globex": {
            "industry": "software & it services",
            "hq_country": "USA",
            "website": "https://www.globex.com/x",
            "size_band": "1001-5000",
            "confidence": "high",
        },
        "Initech": {
            "industry": "Space tourism",
            "hq_country": "Narnia",
            "website": "not a site",
            "confidence": "low",
        },
    }
    return {"companies": [{"id": i, **known[n]} for i, n in enumerate(names, start=1) if n in known]}


def test_research_fills_company_fields_as_inferred_and_only_sends_names(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(user_client, ROWS)
    est = user_client.get(f"{API}/enrichment/estimate", params={"min_people": 2})
    assert est.status_code == 200, est.text
    # Self-employed isn't a company to research; Telenor Pakistan has one person.
    assert est.json()["companies"] == 2 and est.json()["people"] == 4 and est.json()["searches"] == 0

    assert user_client.post(f"{API}/enrichment/runs", json={"min_people": 2}).json()["error"]["code"] == (
        "enrichment.no_ai"
    )
    model = Model([_classify_reply])
    use(model)
    started = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2})
    assert started.status_code == 201, started.text
    run = started.json()
    assert [name for name, _ in sent if name.startswith("enrichment.")] == [service.TASK]
    busy = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2})
    assert busy.status_code == 409

    _run_all(run["id"])
    done = user_client.get(f"{API}/enrichment/runs/{run['id']}").json()
    assert (
        done["status"] == "completed"
        and done["processed"] == 2
        and done["updated"] == 1
        and done["unknown"] == 1
    )
    assert done["model_calls"] == 1

    # The model saw company names, and nothing about the people.
    prompt = json.dumps(model.seen)
    assert "Globex" in prompt and "Initech" in prompt
    for private in ("Lena", "Lahore", "Backend Engineer", "Country Manager", "lena-l"):
        assert private not in prompt

    companies = _companies(user_client)
    g = companies["Globex"]
    assert (g["industry"], g["hq_country"]) == ("Software & IT services", "United States")
    facts = user_client.get(f"{API}/companies/{g['id']}/facts").json()
    assert facts["field_status"]["industry"] == "inferred"
    assert facts["values"]["website"] == "globex.com" and facts["values"]["size_band"] == "1001-5000"
    assert {f["source"] for f in facts["facts"]} == {"llm"}
    # Off-list answers are dropped, not stored.
    i = companies["Initech"]
    assert (i["industry"], i["hq_country"]) == (None, None)

    # Lena now has a company industry for ranking; her own country is still hers.
    cov = user_client.get(f"{API}/enrichment/status").json()["coverage"]
    assert cov["companies_researched"] == 2 and cov["companies_with_industry"] == 1
    assert cov["people_with_company_industry"] == 2
    with get_engine().connect() as conn:
        n = conn.execute(
            select(func.count()).select_from(UsageEvent).where(UsageEvent.feature == "enrichment")
        )
        assert n.scalar() == 1

    # Nothing left to research, unless you ask to redo; redoing with the same answers adds no facts.
    assert user_client.post(f"{API}/enrichment/runs", json={"min_people": 2}).json()["error"]["code"] == (
        "enrichment.nothing"
    )
    use(Model([_classify_reply]))
    redo = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2, "redo": True}).json()
    _run_all(redo["id"])
    assert user_client.get(f"{API}/enrichment/runs/{redo['id']}").json()["summary"]["facts_added"] == 0


def test_your_company_values_win_and_can_be_withdrawn(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    use(Model([_classify_reply]))
    _run_all(user_client.post(f"{API}/enrichment/runs", json={"min_people": 2}).json()["id"])
    gid = _companies(user_client)["Globex"]["id"]

    fixed = user_client.post(
        f"{API}/companies/{gid}/facts",
        json={"field": "hq_country", "value": "UAE", "note": "Their site says Dubai"},
    )
    assert fixed.status_code == 201, fixed.text
    assert fixed.json()["values"]["hq_country"] == "United Arab Emirates"
    assert fixed.json()["field_status"]["hq_country"] == "manually_verified"

    use(Model([_classify_reply]))
    _run_all(user_client.post(f"{API}/enrichment/runs", json={"min_people": 2, "redo": True}).json()["id"])
    assert _companies(user_client)["Globex"]["hq_country"] == "United Arab Emirates"

    back = user_client.delete(f"{API}/companies/{gid}/facts/hq_country")
    assert back.status_code == 200 and back.json()["values"]["hq_country"] == "United States"
    bad = user_client.post(f"{API}/companies/{gid}/facts", json={"field": "employees", "value": "5"})
    assert bad.status_code == 422


def test_web_check_adds_sourced_values_and_ignores_made_up_pages(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(user_client, ROWS)
    page = WebResult(
        "Globex - About", "https://globex.example/about", "Globex is a fintech company based in London."
    )
    web = Web([page])
    model = Model(
        [
            {"companies": []},  # the general-knowledge pass knows nothing
            {
                "industry": "Fintech",
                "hq_country": "United Kingdom",
                "confidence": "medium",
                "source_url": "https://globex.example/about",
            },
            {
                "industry": "Fintech",
                "hq_country": "Germany",
                "confidence": "high",
                "source_url": "https://made-up.example/",
            },
        ]
    )
    use(model, web)
    est = user_client.get(f"{API}/enrichment/estimate", params={"min_people": 2, "use_web": True}).json()
    assert est["searches"] == 2 and est["model_calls"] == 3
    run = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2, "use_web": True}).json()
    _run_all(run["id"])

    companies = _companies(user_client)
    g = user_client.get(f"{API}/companies/{companies['Globex']['id']}/facts").json()
    assert (g["values"]["industry"], g["field_status"]["industry"]) == ("Fintech", "unverified")
    fact = next(f for f in g["facts"] if f["field"] == "industry")
    assert fact["source"] == "research" and fact["evidence_url"] == "https://globex.example/about"
    assert "London" in (fact["evidence_excerpt"] or "")
    # A page that wasn't in the search results is no evidence: Initech's answer stays the model's guess.
    i = user_client.get(f"{API}/companies/{companies['Initech']['id']}/facts").json()
    assert i["field_status"]["hq_country"] == "inferred" and i["values"]["hq_country"] == "Germany"
    assert {q.split('"')[1] for q in web.queries} == {"Globex", "Initech"}
    done = user_client.get(f"{API}/enrichment/runs/{run['id']}").json()
    assert done["searches"] == 2 and done["model_calls"] == 3


def test_a_quota_limit_stops_the_run_and_keeps_progress(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    use(Model([AssistUnavailableError("assist.provider_quota", "Groq's free quota is used up for now.")]))
    run = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2}).json()
    _run_all(run["id"])
    stopped = user_client.get(f"{API}/enrichment/runs/{run['id']}").json()
    assert stopped["status"] == "stopped" and stopped["error_code"] == "assist.provider_quota"
    assert stopped["processed"] == 0
    # Starting again picks up the same companies.
    use(Model([_classify_reply]))
    again = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2})
    assert again.status_code == 201 and again.json()["total"] == 2

    stop = user_client.post(f"{API}/enrichment/runs/{again.json()['id']}/stop").json()
    assert stop["status"] == "stopped"
    assert service.process_batch(uuid.UUID(again.json()["id"])) is False


def test_enrichment_is_private(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    use(Model([_classify_reply]))
    run = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2}).json()
    gid = _companies(user_client)["Globex"]["id"]
    other = new_client()
    sign_up(other, "other-enrichment@example.com")
    assert other.get(f"{API}/enrichment/runs/{run['id']}").status_code == 404
    assert other.post(f"{API}/enrichment/runs/{run['id']}/stop").status_code == 404
    assert other.get(f"{API}/companies/{gid}/facts").status_code == 404
    assert (
        other.post(f"{API}/companies/{gid}/facts", json={"field": "industry", "value": "Legal"}).status_code
        == 404
    )
    assert other.get(f"{API}/enrichment/status").json()["coverage"]["companies"] == 0
    assert other.post(f"{API}/enrichment/detect-countries").json()["people_found"] == 0


def test_a_short_rate_limit_waits_and_carries_on(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    slow = AssistUnavailableError("assist.provider_quota", "Busy.", details={"retry_after": 6.0})
    use(Model([slow, _classify_reply]))
    run = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2}).json()
    with pytest.raises(service.RateLimitedError) as waited:
        service.process_batch(uuid.UUID(run["id"]))
    assert waited.value.seconds == 7.0
    mid = user_client.get(f"{API}/enrichment/runs/{run['id']}").json()
    assert mid["status"] == "processing" and mid["summary"]["waits"] == 1
    _run_all(run["id"])
    done = user_client.get(f"{API}/enrichment/runs/{run['id']}").json()
    assert done["status"] == "completed" and done["updated"] == 1

    # A long wait (a daily limit) stops the run instead.
    daily = AssistUnavailableError("assist.provider_quota", "Used up.", details={"retry_after": 3600.0})
    use(Model([daily]))
    again = user_client.post(f"{API}/enrichment/runs", json={"min_people": 2, "redo": True}).json()
    _run_all(again["id"])
    assert user_client.get(f"{API}/enrichment/runs/{again['id']}").json()["status"] == "stopped"

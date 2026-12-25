"""Phase 8: daily objectives, scoring runs, explained rankings, versioned models and per-contact scores."""

from typing import Any

from fastapi.testclient import TestClient

from app.modules.priorities import engine
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row
from tests.integration.test_contacts import _by_name, _count

API = "/api/v1/priorities"
DAY = "2026-12-19"

PEOPLE = [
    row("Fiona", "Founder", "fiona-founder", "", "Acme", "Co-founder & CEO", "01 Mar 2021"),
    row(
        "Rita",
        "Recruiter",
        "rita-recruiter",
        "rita@globex.example",
        "Globex",
        "Senior Technical Recruiter",
        "01 Jun 2026",
    ),
    row("Sam", "Student", "sam-student", "", "", "Student", "01 Jun 2026"),
    row("Eve", "Engineer", "eve-engineer", "", "Initech", "Software Engineer", "01 Jun 2024"),
]


def _set(client: TestClient, body: dict[str, Any], day: str = DAY) -> Any:
    return client.put(f"{API}/day", params={"date": day}, json=body)


def _run(client: TestClient, day: str = DAY) -> list[dict[str, Any]]:
    response = client.post(f"{API}/runs", json={"date": day})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def _ranking(client: TestClient, objective: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"{API}/ranking", params={"objective": objective, "page_size": 100, **params})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def _names(ranking: dict[str, Any]) -> list[str]:
    return [i["full_name"] for i in ranking["items"]]


def test_objectives_catalog_and_day(user_client: TestClient) -> None:
    catalog = user_client.get(f"{API}/objectives").json()
    keys = [o["key"] for o in catalog]
    assert "founders" in keys and "remote_jobs_pakistan" in keys and len(keys) == 12
    assert next(o for o in catalog if o["key"] == "remote_jobs_pakistan")["default_countries"] == ["Pakistan"]
    assert all(o["current_version"] is None for o in catalog)

    empty = user_client.get(f"{API}/day", params={"date": DAY}).json()
    assert empty["objective"] is None and empty["previous"] is None

    saved = _set(user_client, {"primary_objective": "founders", "countries": [" Pakistan ", "pakistan", ""]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["countries"] == ["Pakistan"]
    again = _set(user_client, {"primary_objective": "founders", "secondary_objective": "referrals"})
    assert again.json()["id"] == saved.json()["id"]  # one objective per day, updated in place

    tomorrow = user_client.get(f"{API}/day", params={"date": "2026-12-20"}).json()
    assert tomorrow["objective"] is None and tomorrow["previous"]["secondary_objective"] == "referrals"

    assert _set(user_client, {"primary_objective": "world_domination"}).status_code == 422
    same = _set(user_client, {"primary_objective": "founders", "secondary_objective": "founders"})
    assert same.status_code == 422
    assert (
        _set(user_client, {"primary_objective": "founders", "work_arrangement": "beach"}).status_code == 422
    )


def test_run_needs_an_objective(user_client: TestClient) -> None:
    response = user_client.post(f"{API}/runs", json={"date": DAY})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "priorities.no_objective"


def test_ranking_is_explained_and_objective_specific(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, PEOPLE)
    _set(user_client, {"primary_objective": "founders", "secondary_objective": "recruiters_hiring_managers"})
    runs = _run(user_client)
    assert [r["objective_key"] for r in runs] == ["founders", "recruiters_hiring_managers"]
    assert all(r["model_version"] == 1 and r["engine_version"] == engine.ENGINE_VERSION for r in runs)

    founders = _ranking(user_client, "founders")
    assert _names(founders)[0] == "Fiona Founder"
    assert "Sam Student" not in _names(founders)  # not a candidate for this objective
    top = founders["items"][0]["score"]
    assert 0 <= top["score"] <= 100 and top["model_version"] == 1
    assert set(top["dimensions"]) == {"fit", "opportunity", "relationship", "evidence"}
    assert any(f["evidence"] == "category" for f in top["positives"])
    assert "email" in top["missing"] and top["recommended_action"]
    assert founders["last_run"]["candidates"] == founders["total"]

    recruiters = _ranking(user_client, "recruiters_hiring_managers")
    assert _names(recruiters)[0] == "Rita Recruiter"
    rita = _by_name(user_client)["Rita Recruiter"]
    scores = user_client.get(f"/api/v1/contacts/{rita['id']}/scores").json()
    by_objective = {s["objective_key"]: s["score"] for s in scores["current"]}
    assert set(by_objective) <= {"founders", "recruiters_hiring_managers"}
    assert by_objective["recruiters_hiring_managers"] > by_objective.get("founders", 0)


def test_unchanged_contacts_are_not_rescored_and_history_is_kept(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(user_client, PEOPLE)
    _set(user_client, {"primary_objective": "expand_network"})
    first = _run(user_client)[0]
    assert first["rescored"] == first["candidates"] > 0
    rows = _count("SELECT count(*) FROM contact_scores")

    second = _run(user_client)[0]
    assert second["rescored"] == 0 and second["unchanged"] == first["candidates"]
    assert _count("SELECT count(*) FROM contact_scores") == rows

    # New preferences change every score's inputs: new current scores, old ones kept as history.
    _set(user_client, {"primary_objective": "expand_network", "industries": ["Software"]})
    third = _run(user_client)[0]
    assert third["rescored"] == first["candidates"]
    assert _count("SELECT count(*) FROM contact_scores") == rows * 2
    assert _count("SELECT count(*) FROM contact_scores WHERE is_current") == rows
    eve = _by_name(user_client)["Eve Engineer"]
    scores = user_client.get(f"/api/v1/contacts/{eve['id']}/scores").json()
    assert len(scores["current"]) == 1 and len(scores["history"]) == 1
    assert "company industry" in scores["current"][0]["missing"]


def test_do_not_contact_leaves_the_ranking(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, PEOPLE)
    _set(user_client, {"primary_objective": "founders"})
    _run(user_client)
    assert "Fiona Founder" in _names(_ranking(user_client, "founders"))

    items = user_client.get(f"/api/v1/jobs/{job['id']}/connections", params={"page_size": 100}).json()[
        "items"
    ]
    fiona = next(i["id"] for i in items if i["full_name"] == "Fiona Founder")
    saved = user_client.put(
        f"/api/v1/jobs/{job['id']}/connections/{fiona}/person", json={"status": "do_not_contact"}
    )
    assert saved.status_code == 200, saved.text
    # Hidden at once, before any new run...
    assert "Fiona Founder" not in _names(_ranking(user_client, "founders"))
    # ...and the next run retires the score.
    run = _run(user_client)[0]
    assert run["dropped"] == 1
    assert (
        _count(
            "SELECT count(*) FROM contact_scores WHERE is_current AND contact_id = "
            "(SELECT id FROM contacts WHERE full_name = 'Fiona Founder')"
        )
        == 0
    )


def test_people_who_have_not_answered_leave_the_ranking(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, PEOPLE)
    fiona = _by_name(user_client)["Fiona Founder"]["id"]
    _set(user_client, {"primary_objective": "founders"})
    _run(user_client)
    assert "Fiona Founder" in _names(_ranking(user_client, "founders"))
    log = {"contact_id": fiona, "purpose": "networking", "channel": "linkedin", "body": "Hi Fiona"}
    for direction, shown in (("outbound", False), ("inbound", True)):
        r = user_client.post(
            "/api/v1/outreach/log", params={"today": DAY}, json={**log, "direction": direction}
        )
        assert r.status_code == 201, r.text
        _run(user_client)
        assert ("Fiona Founder" in _names(_ranking(user_client, "founders"))) is shown, direction


def test_missing_information_queue(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, PEOPLE)
    _set(user_client, {"primary_objective": "remote_jobs_pakistan"})
    _run(user_client)
    ranking = _ranking(user_client, "remote_jobs_pakistan")
    # Nobody's country is known: it's missing for every candidate, and never counted against them.
    assert ranking["missing_counts"]["country"] == ranking["total"] > 0
    for item in ranking["items"]:
        assert not [f for f in item["score"]["negatives"] if f["evidence"] == "country"]
    no_email = _ranking(user_client, "remote_jobs_pakistan", missing="email")
    assert "Rita Recruiter" not in _names(no_email)
    assert _ranking(user_client, "remote_jobs_pakistan", has_missing=False)["total"] == 0
    assert _ranking(user_client, "remote_jobs_pakistan", q="rita")["total"] <= 1


def test_new_model_version_keeps_the_old_one(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, PEOPLE)
    _set(user_client, {"primary_objective": "founders"})
    _run(user_client)
    models = user_client.get(f"{API}/models/founders").json()
    assert [m["version"] for m in models] == [1]
    weights = models[0]["weights"]
    weights["dimensions"] = {"fit": 0.7, "opportunity": 0.1, "relationship": 0.1, "evidence": 0.1}
    created = user_client.post(
        f"{API}/models/founders", json={"weights": weights, "note": "Fit matters most"}
    )
    assert created.status_code == 201, created.text
    assert created.json()["version"] == 2
    bad = {**weights, "dimensions": {"fit": 0.9, "opportunity": 0.9, "relationship": 0, "evidence": 0}}
    assert user_client.post(f"{API}/models/founders", json={"weights": bad}).status_code == 422

    run = _run(user_client)[0]
    assert run["model_version"] == 2 and run["rescored"] == run["candidates"]
    assert all(i["score"]["model_version"] == 2 for i in _ranking(user_client, "founders")["items"])
    assert [m["version"] for m in user_client.get(f"{API}/models/founders").json()] == [2, 1]


def test_scores_are_private(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, PEOPLE)
    _set(user_client, {"primary_objective": "founders"})
    _run(user_client)
    fiona = _by_name(user_client)["Fiona Founder"]

    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(f"/api/v1/contacts/{fiona['id']}/scores").status_code == 404
    assert _ranking(other, "founders")["total"] == 0
    assert other.get(f"{API}/day", params={"date": DAY}).json()["objective"] is None


def test_target_country_filter_is_exact(user_client: TestClient, sent: list[Any]) -> None:
    """Choosing Australia shows only people who live in Australia, never anyone from elsewhere."""
    founders = [
        row("Paul", "Partner", "paul-partner", "", "Karachi Labs", "Founder", "01 Mar 2022"),
        row("Uma", "Unknown", "uma-unknown", "", "Nowhere Co", "Co-founder", "01 Mar 2022"),
    ]
    completed_job(user_client, PEOPLE + founders)
    people = _by_name(user_client)
    for name, country in (("Fiona Founder", "Australia"), ("Paul Partner", "Pakistan")):
        r = user_client.post(
            f"/api/v1/contacts/{people[name]['id']}/facts", json={"field": "country", "value": country}
        )
        assert r.status_code in (200, 201), r.text
    _set(user_client, {"primary_objective": "founders", "countries": ["Australia"]})
    _run(user_client)

    everyone = _ranking(user_client, "founders")
    assert {"Fiona Founder", "Paul Partner", "Uma Unknown"} <= set(_names(everyone))

    only = _ranking(user_client, "founders", country=["Australia"])
    assert _names(only) == ["Fiona Founder"] and only["total"] == 1
    assert all(i["country"] == "Australia" for i in only["items"])
    assert _names(_ranking(user_client, "founders", country=["AU"])) == ["Fiona Founder"]  # ISO code

    with_unknown = _ranking(user_client, "founders", country=["Australia"], unknown_country=True)
    assert "Fiona Founder" in _names(with_unknown)
    assert all(i["country"] in (None, "Australia") for i in with_unknown["items"])
    assert "Uma Unknown" in _names(with_unknown)
    assert "Paul Partner" not in _names(with_unknown)  # known to be elsewhere: never shown

    bad = user_client.get(f"{API}/ranking", params={"objective": "founders", "country": "Narnia"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "country.unknown"

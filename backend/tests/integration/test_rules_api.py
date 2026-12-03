"""The user's own rules and categories on real PostgreSQL: they apply to every file, earlier and later,
and to people who weren't in any earlier file."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.session import get_engine
from app.modules.rules import reclassify, service
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row

FIRST = [
    row("Ann", "Lee", "ann-lee", "", "Acme", "Visionary", "10 Jan 2025"),
    row("Bob", "Ray", "bob-ray", "", "Acme Inc.", "visionary", "12 Jan 2025"),
    row("Cat", "Kim", "cat-kim", "", "ACME (Pvt) Ltd", "HR Manager", "05 Mar 2025"),
    row("Dan", "Fox", None, "", "Beta", "Chief Visionary", "06 Mar 2025"),
]
LATER = [
    row("Ann", "Lee", "ann-lee", "", "Acme", "Visionary", "10 Jan 2025"),
    row(
        "Eve", "New", "eve-new", "", "Gamma", "Visionary in Residence", "01 Dec 2026"
    ),  # nobody had this title before
]


def _people(client: TestClient, job_id: str, **params: Any) -> dict[str, dict[str, Any]]:
    response = client.get(f"/api/v1/jobs/{job_id}/connections", params={"page_size": 200, **params})
    assert response.status_code == 200, response.text
    return {i["first_name"]: i for i in response.json()["items"]}


def _job(client: TestClient, job_id: str) -> dict[str, Any]:
    return client.get(f"/api/v1/jobs/{job_id}").json()  # type: ignore[no-any-return]


def _counts(client: TestClient, job_id: str) -> dict[str, int]:
    return {c["key"]: c["count"] for c in _job(client, job_id)["category_counts"] if c["count"]}


def _rule(client: TestClient, **body: Any) -> Any:
    return client.post("/api/v1/rules", json=body)


# --- Rules apply everywhere ------------------------------------------------------------------------------------


def test_a_rule_applies_to_earlier_files_later_files_and_new_people(
    user_client: TestClient, run_tasks: list[Any]
) -> None:
    first = completed_job(user_client, FIRST)["id"]
    assert {p: v["categories"] for p, v in _people(user_client, first).items()} == {
        "Ann": ["other"],
        "Bob": ["other"],
        "Cat": ["hr_recruitment"],
        "Dan": ["c_level"],
    }
    created = _rule(
        user_client, kind="category", match="contains", phrase="visionary", add_categories=["consulting"]
    )
    assert created.status_code == 201, created.text
    assert run_tasks[-1][0] == "rules.reclassify"

    people = _people(user_client, first)
    assert people["Ann"]["categories"] == ["consulting"] and people["Bob"]["categories"] == ["consulting"]
    assert people["Dan"]["categories"] == ["c_level", "consulting"]  # added to the built-in answer
    assert people["Ann"]["auto_categories"] == ["consulting"]
    assert _counts(user_client, first) == {"c_level": 1, "consulting": 3, "hr_recruitment": 1}
    assert _job(user_client, first)["rules_current"] is True

    later = completed_job(user_client, LATER)["id"]
    later_people = _people(user_client, later)
    assert later_people["Eve"]["categories"] == ["consulting"]  # a stranger with a matching title
    assert later_people["Ann"]["categories"] == ["consulting"]

    rule_id = created.json()["id"]
    assert user_client.delete(f"/api/v1/rules/{rule_id}").status_code == 204
    assert _people(user_client, first)["Ann"]["categories"] == ["other"]
    assert _people(user_client, later)["Eve"]["categories"] == ["other"]
    assert "consulting" not in _counts(user_client, later)


def test_exact_rule_remove_rule_and_seniority_rule(user_client: TestClient, run_tasks: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    _rule(user_client, kind="category", match="exact", phrase="VISIONARY", add_categories=["founder"])
    _rule(
        user_client,
        kind="category",
        phrase="hr manager",
        add_categories=["operations"],
        remove_categories=["hr_recruitment"],
    )
    _rule(user_client, kind="seniority", phrase="visionary", level="director")
    people = _people(user_client, job)
    assert people["Ann"]["categories"] == ["founder"]  # exact title
    assert people["Dan"]["categories"] == ["c_level"]  # "Chief Visionary" isn't exactly "Visionary"
    assert people["Cat"]["categories"] == ["operations"]
    # The user's level rule beats both the built-in level and the one an added Founder category would give.
    assert people["Ann"]["seniority"] == "director"
    assert people["Dan"]["seniority"] == "director"
    assert set(_people(user_client, job, seniority=["director"])) == {"Ann", "Bob", "Dan"}


def test_a_person_fix_beats_the_rules(user_client: TestClient, run_tasks: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    bob = _people(user_client, job)["Bob"]["id"]
    user_client.put(f"/api/v1/jobs/{job}/connections/{bob}/categories", json={"categories": ["finance"]})
    _rule(user_client, kind="category", phrase="visionary", add_categories=["consulting"])
    bob_now = _people(user_client, job)["Bob"]
    assert bob_now["categories"] == ["finance"] and bob_now["auto_categories"] == ["consulting"]
    user_client.delete(f"/api/v1/jobs/{job}/connections/{bob}/categories")
    assert _people(user_client, job)["Bob"]["categories"] == [
        "consulting"
    ]  # back to the rules, including the user's


def test_rule_validation(user_client: TestClient, run_tasks: list[Any]) -> None:
    bad = [
        {"kind": "category", "phrase": "x"},  # no effect
        {"kind": "category", "phrase": "x", "add_categories": ["finance"], "remove_categories": ["finance"]},
        {"kind": "category", "phrase": "x", "add_categories": ["other"]},
        {"kind": "category", "phrase": "x", "add_categories": ["finance"], "level": "senior"},
        {"kind": "seniority", "phrase": "x", "level": "boss"},
        {"kind": "seniority", "phrase": "x", "level": "unknown"},
        {"kind": "seniority", "phrase": "x", "level": "senior", "add_categories": ["finance"]},
        {"kind": "category", "phrase": "!!!", "add_categories": ["finance"]},
        {"kind": "category", "match": "fuzzy", "phrase": "x", "add_categories": ["finance"]},
        {"kind": "category", "phrase": "x" * 101, "add_categories": ["finance"]},
    ]
    for body in bad:
        response = _rule(user_client, **body)
        assert response.status_code == 422, body
    unknown = _rule(user_client, kind="category", phrase="x", add_categories=["c_0123456789"])
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "categories.unknown"
    assert (
        _rule(user_client, kind="category", phrase="Sr. Visionary", add_categories=["finance"]).status_code
        == 201
    )
    duplicate = _rule(user_client, kind="category", phrase="senior  visionary", add_categories=["marketing"])
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "rules.duplicate"
    # The same phrase may have a seniority rule and an exact rule too.
    assert _rule(user_client, kind="seniority", phrase="Sr. Visionary", level="senior").status_code == 201
    assert (
        _rule(
            user_client, kind="category", match="exact", phrase="Sr. Visionary", add_categories=["finance"]
        ).status_code
        == 201
    )


def test_rules_list_update_and_limit(
    user_client: TestClient, run_tasks: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    rule = _rule(user_client, kind="category", phrase="visionary", add_categories=["consulting"]).json()
    updated = user_client.put(
        f"/api/v1/rules/{rule['id']}",
        json={"kind": "category", "phrase": "dreamer", "add_categories": ["marketing"]},
    )
    assert updated.status_code == 200 and updated.json()["phrase"] == "dreamer"
    assert [r["phrase"] for r in user_client.get("/api/v1/rules").json()] == ["dreamer"]
    monkeypatch.setattr(service, "MAX_RULES", 1)
    too_many = _rule(user_client, kind="category", phrase="other one", add_categories=["finance"])
    assert too_many.status_code == 409 and too_many.json()["error"]["code"] == "rules.too_many"


# --- Own categories --------------------------------------------------------------------------------------------


def test_own_category_works_everywhere_and_deleting_it_cleans_up(
    user_client: TestClient, run_tasks: list[Any]
) -> None:
    job = completed_job(user_client, FIRST)["id"]
    created = user_client.post("/api/v1/categories", json={"label": "  Visionaries  "})
    assert created.status_code == 201, created.text
    key = created.json()["key"]
    assert created.json() == {"key": key, "label": "Visionaries", "custom": True}
    listed = user_client.get("/api/v1/categories").json()
    assert listed[-1]["key"] == key and len(listed) == 15

    _rule(user_client, kind="category", phrase="visionary", add_categories=[key])
    assert set(_people(user_client, job, categories=[key])) == {"Ann", "Bob", "Dan"}
    assert _counts(user_client, job)[key] == 3
    companies = user_client.get(f"/api/v1/jobs/{job}/companies", params={"categories": [key]}).json()
    assert companies["items"][0]["categories"] == {key: 2}
    export = user_client.get(f"/api/v1/jobs/{job}/export.csv", params={"categories": [key]}).text
    assert "Visionaries" in export
    cat = _people(user_client, job)["Cat"]["id"]
    fixed = user_client.put(
        f"/api/v1/jobs/{job}/connections/{cat}/categories", json={"categories": [key, "finance"]}
    )
    assert fixed.json()["categories"] == ["finance", key]  # built-in first, then own, whatever the order sent

    renamed = user_client.patch(f"/api/v1/categories/{key}", json={"label": "Dreamers"})
    assert renamed.json()["label"] == "Dreamers"
    assert (
        next(c for c in _job(user_client, job)["category_counts"] if c["key"] == key)["label"] == "Dreamers"
    )

    assert user_client.delete(f"/api/v1/categories/{key}").status_code == 204
    people = _people(user_client, job)
    assert people["Ann"]["categories"] == ["other"]
    assert people["Cat"]["categories"] == ["finance"] and people["Cat"]["categories_overridden"] is True
    assert user_client.get("/api/v1/rules").json() == []  # its only effect was the deleted category
    assert key not in _counts(user_client, job)


def test_category_names_are_unique_and_private(user_client: TestClient, run_tasks: list[Any]) -> None:
    key = user_client.post("/api/v1/categories", json={"label": "Investors"}).json()["key"]
    for label in ("investors", "Founder"):
        response = user_client.post("/api/v1/categories", json={"label": label})
        assert response.status_code == 409 and response.json()["error"]["code"] == "categories.duplicate"
    assert user_client.post("/api/v1/categories", json={"label": "   "}).status_code == 422
    assert user_client.patch("/api/v1/categories/founder", json={"label": "X"}).status_code == 404
    other = new_client()
    sign_up(other, "other@example.com")
    assert other.patch(f"/api/v1/categories/{key}", json={"label": "Mine"}).status_code == 404
    assert other.delete(f"/api/v1/categories/{key}").status_code == 404
    assert len(other.get("/api/v1/categories").json()) == 14
    # Someone else's category key can't be used in a rule.
    assert _rule(other, kind="category", phrase="x", add_categories=[key]).status_code == 422


def test_rules_are_private(user_client: TestClient, run_tasks: list[Any]) -> None:
    rule = _rule(user_client, kind="category", phrase="visionary", add_categories=["consulting"]).json()
    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get("/api/v1/rules").json() == []
    body = {"kind": "category", "phrase": "x", "add_categories": ["finance"]}
    assert other.put(f"/api/v1/rules/{rule['id']}", json=body).status_code == 404
    assert other.delete(f"/api/v1/rules/{rule['id']}").status_code == 404
    # The owner's rule never classifies the other user's results.
    their_job = completed_job(other, FIRST)["id"]
    assert _people(other, their_job)["Ann"]["categories"] == ["other"]


# --- Re-applying -----------------------------------------------------------------------------------------------


def test_results_older_than_the_rules_are_reclassified_when_opened(
    user_client: TestClient, sent: list[Any]
) -> None:
    job = completed_job(user_client, FIRST)
    assert job["rules_current"] is True
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE users SET rules_revision = rules_revision + 1"))
    stale = _job(user_client, job["id"])
    assert stale["rules_current"] is False
    assert [name for name, _ in sent].count("rules.reclassify") == 1
    _job(user_client, job["id"])  # asking again within a minute doesn't queue another
    assert [name for name, _ in sent].count("rules.reclassify") == 1
    owner = sent[-1][1][0]
    assert reclassify.run(uuid.UUID(owner)) is not None
    assert _job(user_client, job["id"])["rules_current"] is True


def test_reclassify_is_idempotent_and_locked(user_client: TestClient, run_tasks: list[Any]) -> None:
    completed_job(user_client, FIRST)
    _rule(user_client, kind="category", phrase="visionary", add_categories=["consulting"])
    owner = uuid.UUID(run_tasks[-1][1][0])
    assert reclassify.run(owner) == 0  # nothing left to change
    with get_engine().connect() as conn, conn.begin():
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"reclassify:{owner}"}
        )
        assert reclassify.run(owner) is None  # another run holds the lock: the task retries later


# --- Preview and built-in rules ----------------------------------------------------------------------------------


def test_preview(user_client: TestClient, run_tasks: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    rule = _rule(user_client, kind="category", phrase="visionary", add_categories=["consulting"]).json()
    body = {
        "position": "Chief Visionary",
        "job_id": job,
        "draft": {"kind": "seniority", "phrase": "visionary", "level": "entry"},
    }
    out = user_client.post("/api/v1/rules/preview", json=body).json()
    assert out["builtin"] == {"categories": ["c_level"], "seniority": "executive"}
    assert out["current"] == {"categories": ["c_level", "consulting"], "seniority": "executive"}
    assert out["matched_rule_ids"] == [rule["id"]]
    assert out["with_draft"] == {"categories": ["c_level", "consulting"], "seniority": "entry"}
    assert out["draft_matches_title"] is True and out["draft_matches_in_job"] == 3
    plain = user_client.post("/api/v1/rules/preview", json={"position": "Barista"}).json()
    assert plain["with_draft"] is None and plain["current"]["categories"] == ["other"]


def test_builtin_rules_are_listed(client: TestClient) -> None:
    out = client.get("/api/v1/rules/builtin").json()
    founder = next(c for c in out["categories"] if c["key"] == "founder")
    assert "co founder" in founder["phrases"] and founder["only_at_start"] == ["owner"]
    assert "process owner" in founder["not_when"]
    assert [lvl["key"] for lvl in out["seniority"]] == ["executive", "director", "senior", "entry"]
    assert out["abbreviations"]["sr"] == "senior"


# --- Company names --------------------------------------------------------------------------------------------------


def test_company_spellings_group_together(user_client: TestClient, run_tasks: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    companies = user_client.get(f"/api/v1/jobs/{job}/companies").json()["items"]
    acme = companies[0]
    assert acme["key"] == "acme" and acme["count"] == 3
    assert set(_people(user_client, job, company_is="ACME, Inc")) == {"Ann", "Bob", "Cat"}


def test_lists_keep_creation_order(user_client: TestClient, run_tasks: list[Any]) -> None:
    for phrase in ("first", "second", "third"):
        assert (
            _rule(user_client, kind="category", phrase=phrase, add_categories=["finance"]).status_code == 201
        )
    assert [r["phrase"] for r in user_client.get("/api/v1/rules").json()] == ["third", "second", "first"]
    for label in ("Zebra", "Alpha", "Mango"):
        user_client.post("/api/v1/categories", json={"label": label})
    own = [c["label"] for c in user_client.get("/api/v1/categories").json() if c["custom"]]
    assert own == ["Zebra", "Alpha", "Mango"]

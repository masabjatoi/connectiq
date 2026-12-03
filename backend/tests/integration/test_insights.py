"""Phase 2 on real PostgreSQL: category fixes, unrecognised titles, changes between uploads, companies, stats."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row

FIRST = [
    row("Ann", "Lee", "ann-lee", "", "Acme", "Visionary", "10 Jan 2025"),
    row("Bob", "Ray", "bob-ray", "", "ACME", "visionary", "12 Jan 2025"),
    row("Cat", "Kim", "cat-kim", "", "Beta", "HR Manager", "05 Mar 2025"),
    row("Dan", "Fox", None, "", "Beta", "Visionary", "06 Mar 2025"),  # no profile URL
    row("Eve", "Day", "eve-day", "", "Gamma", "Founder", "20 Jun 2025"),
    row("Fay", "Oak", "fay-oak", "", "", "Dreamer", ""),
]
SECOND = [
    row("Ann", "Lee", "ann-lee", "", "Acme", "Visionary", "10 Jan 2025"),
    row("Cat", "Kim", "cat-kim", "", "Beta", "HR Manager", "05 Mar 2025"),
    row("Eve", "Day", "eve-day", "", "Gamma", "Founder", "20 Jun 2025"),
    row("Gus", "New", "gus-new", "", "Delta", "Data Engineer", "01 Dec 2026"),
]


def _people(client: TestClient, job_id: str, **params: Any) -> dict[str, dict[str, Any]]:
    response = client.get(f"/api/v1/jobs/{job_id}/connections", params={"page_size": 200, **params})
    assert response.status_code == 200, response.text
    return {i["first_name"]: i for i in response.json()["items"]}


def _counts(client: TestClient, job_id: str) -> dict[str, int]:
    job = client.get(f"/api/v1/jobs/{job_id}").json()
    return {c["key"]: c["count"] for c in job["category_counts"] if c["count"]}


def _fix(client: TestClient, job_id: str, connection_id: str, categories: list[str]) -> Any:
    return client.put(
        f"/api/v1/jobs/{job_id}/connections/{connection_id}/categories", json={"categories": categories}
    )


# --- Category fixes -----------------------------------------------------------------------------------------


def test_fix_changes_categories_and_counts(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    assert _counts(user_client, job) == {"founder": 1, "hr_recruitment": 1, "other": 4}
    ann = _people(user_client, job)["Ann"]
    response = _fix(user_client, job, ann["id"], ["founder", "c_level"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["categories"] == ["founder", "c_level"]
    assert body["auto_categories"] == ["other"]
    assert body["categories_overridden"] is True
    assert _counts(user_client, job) == {"founder": 2, "c_level": 1, "hr_recruitment": 1, "other": 3}
    assert set(_people(user_client, job, categories=["founder"])) == {"Ann", "Eve"}


def test_fix_validation(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    ann = _people(user_client, job)["Ann"]["id"]
    for categories in ([], ["nope"], ["other", "founder"], ["founder"] * 6):
        response = _fix(user_client, job, ann, categories)
        assert response.status_code == 422, categories
        assert response.json()["error"]["code"] == "request.invalid"
    # Order and duplicates don't matter: one stable order is stored.
    assert _fix(user_client, job, ann, ["sales_bd", "founder", "founder"]).json()["categories"] == [
        "founder",
        "sales_bd",
    ]


def test_fix_follows_the_person_into_a_newer_file_and_can_be_undone(
    user_client: TestClient, sent: list[Any]
) -> None:
    first = completed_job(user_client, FIRST)["id"]
    _fix(user_client, first, _people(user_client, first)["Ann"]["id"], ["consulting"])

    second = completed_job(user_client, SECOND)["id"]
    ann = _people(user_client, second)["Ann"]
    assert ann["categories"] == ["consulting"] and ann["categories_overridden"] is True
    assert _counts(user_client, second)["consulting"] == 1

    response = user_client.delete(f"/api/v1/jobs/{second}/connections/{ann['id']}/categories")
    assert response.status_code == 200, response.text
    assert response.json()["categories"] == ["other"]
    assert response.json()["categories_overridden"] is False
    # Undone everywhere the person appears, and gone for files processed later.
    assert _people(user_client, first)["Ann"]["categories"] == ["other"]
    assert "consulting" not in _counts(user_client, first)
    third = completed_job(user_client, [*SECOND, row("Hal", "Ng", "hal-ng", "", "X", "Engineer")])["id"]
    assert _people(user_client, third)["Ann"]["categories_overridden"] is False


def test_fix_without_profile_url_stays_on_that_row(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    dan = _people(user_client, job)["Dan"]
    assert _fix(user_client, job, dan["id"], ["marketing"]).status_code == 200
    people = _people(user_client, job)
    assert people["Dan"]["categories"] == ["marketing"]
    assert people["Ann"]["categories"] == ["other"]  # same title, untouched


def test_fix_all_with_a_title(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    response = user_client.post(
        f"/api/v1/jobs/{job}/categories/by-title",
        json={"title": "  VISIONARY ", "categories": ["consulting"]},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"updated": 3}  # Ann, Bob and Dan, whatever the case
    assert set(_people(user_client, job, categories=["consulting"])) == {"Ann", "Bob", "Dan"}
    assert _counts(user_client, job) == {"consulting": 3, "founder": 1, "hr_recruitment": 1, "other": 1}
    titles = user_client.get(f"/api/v1/jobs/{job}/unmatched-titles").json()
    assert titles["items"][0] == {"title": "Visionary", "count": 3, "fixed": 3}
    missing = user_client.post(
        f"/api/v1/jobs/{job}/categories/by-title", json={"title": "Nobody", "categories": ["finance"]}
    )
    assert missing.json() == {"updated": 0}


def test_fixes_are_private_to_their_owner(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    ann = _people(user_client, job)["Ann"]["id"]
    intruder = new_client()
    sign_up(intruder, "intruder@example.com")
    assert _fix(intruder, job, ann, ["founder"]).status_code == 404
    assert intruder.delete(f"/api/v1/jobs/{job}/connections/{ann}/categories").status_code == 404
    by_title = intruder.post(
        f"/api/v1/jobs/{job}/categories/by-title", json={"title": "Visionary", "categories": ["founder"]}
    )
    assert by_title.status_code == 404
    for path in ("unmatched-titles", "changes", "changes/added", "companies", "stats"):
        assert intruder.get(f"/api/v1/jobs/{job}/{path}").status_code == 404, path
    # The intruder's own fix for the same person never touches the owner's data.
    own = completed_job(intruder, FIRST)["id"]
    _fix(intruder, own, _people(intruder, own)["Ann"]["id"], ["finance"])
    assert _people(user_client, job)["Ann"]["categories"] == ["other"]
    assert _fix(user_client, job, str(uuid.uuid4()), ["founder"]).status_code == 404


# --- Unrecognised titles -----------------------------------------------------------------------------------------


def test_unmatched_titles(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    body = user_client.get(f"/api/v1/jobs/{job}/unmatched-titles").json()
    assert body["connections"] == 4 and body["titles"] == 2
    assert body["items"] == [
        {"title": "Visionary", "count": 3, "fixed": 0},
        {"title": "Dreamer", "count": 1, "fixed": 0},
    ]
    assert (
        len(user_client.get(f"/api/v1/jobs/{job}/unmatched-titles", params={"limit": 1}).json()["items"]) == 1
    )


# --- Changes between uploads ---------------------------------------------------------------------------------------


def test_changes_since_the_previous_upload(user_client: TestClient, sent: list[Any]) -> None:
    first = completed_job(user_client, FIRST)["id"]
    assert user_client.get(f"/api/v1/jobs/{first}/changes").json() == {
        "base": None,
        "added": 0,
        "removed": 0,
        "in_both": 0,
        "without_url": 0,
    }
    second = completed_job(user_client, SECOND)["id"]
    body = user_client.get(f"/api/v1/jobs/{second}/changes").json()
    assert body["base"]["job_id"] == first
    assert body["base"]["filename"] == "Connections.csv"
    assert body["base"]["connections"] == 6
    assert (body["added"], body["removed"], body["in_both"], body["without_url"]) == (1, 2, 3, 1)

    added = user_client.get(f"/api/v1/jobs/{second}/changes/added").json()
    assert [i["first_name"] for i in added["items"]] == ["Gus"] and added["total"] == 1
    removed = user_client.get(f"/api/v1/jobs/{second}/changes/removed").json()
    assert [i["first_name"] for i in removed["items"]] == ["Bob", "Fay"]  # newest first, no date last

    # Comparing the other way round swaps the lists.
    reverse = user_client.get(f"/api/v1/jobs/{first}/changes", params={"against": second}).json()
    assert (reverse["added"], reverse["removed"]) == (2, 1)


def test_changes_refuse_a_bad_comparison(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    same = user_client.get(f"/api/v1/jobs/{job}/changes", params={"against": job})
    assert same.status_code == 422 and same.json()["error"]["code"] == "changes.same_job"
    other = user_client.get(f"/api/v1/jobs/{job}/changes", params={"against": str(uuid.uuid4())})
    assert other.status_code == 422 and other.json()["error"]["code"] == "changes.base_unavailable"
    assert user_client.get(f"/api/v1/jobs/{job}/changes/sideways").status_code == 422


# --- Companies -----------------------------------------------------------------------------------------------------


def test_companies(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    body = user_client.get(f"/api/v1/jobs/{job}/companies").json()
    assert body["total"] == 3
    assert [(c["name"].lower(), c["count"]) for c in body["items"]] == [
        ("acme", 2),
        ("beta", 2),
        ("gamma", 1),
    ]
    beta = body["items"][1]
    assert beta["categories"] == {"hr_recruitment": 1, "other": 1}
    assert beta["seniority"] == {"senior": 1, "mid": 1}

    hr = user_client.get(f"/api/v1/jobs/{job}/companies", params={"categories": ["hr_recruitment"]}).json()
    assert [(c["name"], c["count"]) for c in hr["items"]] == [("Beta", 1)]
    assert [
        c["name"]
        for c in user_client.get(f"/api/v1/jobs/{job}/companies", params={"q": "gam"}).json()["items"]
    ] == ["Gamma"]
    by_name = user_client.get(f"/api/v1/jobs/{job}/companies", params={"sort": "name", "page_size": 2}).json()
    assert [c["name"].lower() for c in by_name["items"]] == ["acme", "beta"] and by_name["total"] == 3
    # A company's count matches the results filtered to exactly that company.
    acme = body["items"][0]["name"]
    assert len(_people(user_client, job, company_is=acme)) == 2


# --- Chart numbers -------------------------------------------------------------------------------------------------


def test_stats(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client, FIRST)["id"]
    body = user_client.get(f"/api/v1/jobs/{job}/stats").json()
    assert body["by_month"] == [
        {"month": "2025-01", "count": 2},
        {"month": "2025-02", "count": 0},
        {"month": "2025-03", "count": 2},
        {"month": "2025-04", "count": 0},
        {"month": "2025-05", "count": 0},
        {"month": "2025-06", "count": 1},
    ]
    assert (body["with_date"], body["without_date"]) == (5, 1)
    levels = {lvl["key"]: lvl["count"] for lvl in body["by_seniority"]}
    assert levels == {"executive": 1, "director": 0, "senior": 1, "mid": 4, "entry": 0, "unknown": 0}

from datetime import date
from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import completed_job, row


def _names(client: TestClient, job_id: str, **params: Any) -> list[str]:
    response = client.get(f"/api/v1/jobs/{job_id}/connections", params={"page_size": 200, **params})
    assert response.status_code == 200, response.text
    return [i["full_name"] for i in response.json()["items"]]


def test_result_rows_carry_what_the_user_needs(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)
    item = user_client.get(
        f"/api/v1/jobs/{job['id']}/connections", params={"categories": ["founder"]}
    ).json()["items"][0]
    assert item["full_name"] == "Ada Lovelace"
    assert item["profile_url"] == "https://www.linkedin.com/in/ada-lovelace"
    assert item["position"] == "Co-Founder & CEO"
    assert item["company"] == "Analytical Engines"
    assert item["email"] == "ada@example.com"
    assert item["connected_on"] == "2026-12-02"
    assert item["categories"] == ["founder", "c_level"]


def test_filters(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    assert _names(user_client, job, categories=["hr_recruitment"]) == ["Grace Hopper", "Ada Lovelace"]
    assert set(_names(user_client, job, categories=["founder", "sales_bd"])) == {
        "Ada Lovelace",
        "Katherine Johnson",
    }
    assert _names(user_client, job, q="TURING") == ["Alan Turing"]
    assert _names(user_client, job, q="engineer") == ["Alan Turing"]  # position is searchable
    assert _names(user_client, job, company="bletch") == ["Alan Turing"]
    assert _names(user_client, job, connected_from="2026-01-01", connected_to="2026-12-31") == [
        "Ada Lovelace",
        "Katherine Johnson",
        "Ada Lovelace",
    ]
    assert _names(user_client, job, has_email="true") == ["Ada Lovelace"]
    assert _names(user_client, job, missing=["company"]) == ["Katherine Johnson"]
    assert _names(user_client, job, missing=["position"]) == ["Edsger Dijkstra"]
    assert _names(user_client, job, q="100%_") == []  # LIKE wildcards are literal


def test_invalid_filters_are_refused(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    bad = user_client.get(f"/api/v1/jobs/{job}/connections", params={"categories": ["astronaut"]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "request.invalid_filters"
    reversed_dates = user_client.get(
        f"/api/v1/jobs/{job}/connections",
        params={"connected_from": "2026-02-01", "connected_to": "2026-01-01"},
    )
    assert reversed_dates.status_code == 422
    assert user_client.get(f"/api/v1/jobs/{job}/connections", params={"page_size": 0}).status_code == 422


def test_sorting_and_pagination(user_client: TestClient, sent: list[Any]) -> None:
    rows = [
        row(first=f"P{i:02d}", last="X", slug=f"p{i}", connected=f"{i + 1:02d} Jan 2026") for i in range(25)
    ]
    job = completed_job(user_client, rows)["id"]
    by_name_desc = _names(user_client, job, sort="name", order="desc")
    assert by_name_desc[0] == "P24 X" and by_name_desc[-1] == "P00 X"
    pages = [
        user_client.get(
            f"/api/v1/jobs/{job}/connections", params={"page": p, "page_size": 10, "sort": "connected_on"}
        ).json()
        for p in (1, 2, 3)
    ]
    assert [p["total"] for p in pages] == [25, 25, 25]
    seen = [i["full_name"] for p in pages for i in p["items"]]
    assert len(seen) == 25 and len(set(seen)) == 25  # no row on two pages, none missing
    assert pages[0]["items"][0]["connected_on"] == date(2026, 1, 1).isoformat()


def test_issues_list(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    issues = user_client.get(f"/api/v1/jobs/{job}/issues").json()
    assert issues["total"] == 2
    codes = {(i["code"], i["duplicate_of_row"]) for i in issues["items"]}
    assert codes == {("row.no_identity", None), ("row.duplicate", 5)}  # Ada is line 5 of the file
    assert all(i["message"] for i in issues["items"])
    only = user_client.get(f"/api/v1/jobs/{job}/issues", params={"severity": "duplicate"}).json()
    assert only["total"] == 1


def test_export_follows_the_filters_and_is_formula_safe(user_client: TestClient, sent: list[Any]) -> None:
    rows = [
        row(first="=cmd", last="X", slug="evil", position="Founder"),
        row(first="Bo", last="Y", slug="bo", position="Recruiter"),
    ]
    job = completed_job(user_client, rows)["id"]
    response = user_client.get(f"/api/v1/jobs/{job}/export.csv", params={"categories": ["founder"]})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    lines = response.text.lstrip("﻿").splitlines()
    assert lines[0].startswith("First Name,Last Name,Profile URL")
    assert len(lines) == 2 and lines[1].startswith("'=cmd,X,")


def test_meta_categories(client: TestClient) -> None:
    categories = client.get("/api/v1/meta/categories").json()
    assert {"key": "founder", "label": "Founder"} in categories
    assert {"key": "hr_recruitment", "label": "HR & Recruitment"} in categories


def test_seniority_filter_column_and_export(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    assert set(_names(user_client, job, seniority=["senior"])) == {
        "Alan Turing",
        "Ada Lovelace",
    }  # HR Manager
    assert _names(user_client, job, seniority=["executive"]) == ["Ada Lovelace"]
    assert _names(user_client, job, seniority=["unknown"]) == ["Edsger Dijkstra"]
    assert _names(user_client, job, seniority=["senior"], categories=["hr_recruitment"]) == ["Ada Lovelace"]
    item = user_client.get(f"/api/v1/jobs/{job}/connections", params={"q": "turing"}).json()["items"][0]
    assert item["seniority"] == "senior"
    bad = user_client.get(f"/api/v1/jobs/{job}/connections", params={"seniority": ["boss"]})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "request.invalid_filters"
    csv_text = user_client.get(f"/api/v1/jobs/{job}/export.csv", params={"seniority": ["executive"]}).text
    header, first = (line.split(",") for line in csv_text.splitlines()[:2])
    assert first[header.index("Seniority")] == "VP / C-level / Founder"
    assert header[-8:] == [
        "Country", "Location", "Status", "Score", "Tags", "Next Follow-up", "Last Contacted", "Notes"
    ]  # fmt: skip
    assert first[header.index("Status")] == "Not contacted"


def test_company_is_matches_exactly(user_client: TestClient, sent: list[Any]) -> None:
    rows = [
        row("A", "One", "a-one", "", "Acme", "Engineer"),
        row("B", "Two", "b-two", "", "ACME", "Recruiter"),
        row("C", "Three", "c-three", "", "Acme Labs", "Engineer"),
    ]
    job = completed_job(user_client, rows)["id"]
    assert set(_names(user_client, job, company_is="acme")) == {"A One", "B Two"}
    assert len(_names(user_client, job, company="acme")) == 3  # "contains" also finds Acme Labs


def test_meta_seniority(client: TestClient) -> None:
    levels = client.get("/api/v1/meta/seniority").json()
    assert [level["key"] for level in levels] == [
        "executive",
        "director",
        "senior",
        "mid",
        "entry",
        "unknown",
    ]

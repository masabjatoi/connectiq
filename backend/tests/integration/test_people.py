"""Phase 5: saved details per person, contact history, the import, and carrying them over to a newer export."""

from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row


def _items(client: TestClient, job_id: str, **params: Any) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/jobs/{job_id}/connections", params={"page_size": 200, **params})
    assert response.status_code == 200, response.text
    return response.json()["items"]  # type: ignore[no-any-return]


def _id(client: TestClient, job_id: str, name: str) -> str:
    return next(i["id"] for i in _items(client, job_id) if i["full_name"] == name)


def _person_url(job_id: str, connection_id: str) -> str:
    return f"/api/v1/jobs/{job_id}/connections/{connection_id}/person"


def _import(client: TestClient, text: str, name: str = "people.csv") -> Any:
    return client.post("/api/v1/people/import", files={"file": (name, text.encode(), "text/csv")})


def test_save_read_and_show_on_results(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    ada = _id(user_client, job, "Ada Lovelace")

    empty = user_client.get(_person_url(job, ada)).json()
    assert empty["saved"] is False and empty["status"] == "not_contacted" and empty["events"] == []

    body = {
        "country": "  United   Kingdom ",
        "location": "London",
        "status": "to_contact",
        "score": 70,
        "tags": ["Top 20", "top 20", "AI"],
        "notes": "Met at a meetup.\r\nAsk about evals.",
        "next_follow_up": "2026-12-24",
    }
    saved = user_client.put(_person_url(job, ada), json=body)
    assert saved.status_code == 200, saved.text
    out = saved.json()
    assert out["saved"] is True
    assert out["country"] == "United Kingdom"
    assert out["tags"] == ["Top 20", "AI"]
    assert out["notes"] == "Met at a meetup.\nAsk about evals."

    item = next(i for i in _items(user_client, job) if i["id"] == ada)
    assert item["person"] == {
        "country": "United Kingdom",
        "status": "to_contact",
        "score": 70,
        "tags": ["Top 20", "AI"],
        "next_follow_up": "2026-12-24",
        "last_contacted_on": None,
        "has_notes": True,
    }
    others = [i for i in _items(user_client, job) if i["id"] != ada]
    assert all(i["person"] is None for i in others)


def test_invalid_details_are_refused(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    ada = _id(user_client, job, "Ada Lovelace")
    assert user_client.put(_person_url(job, ada), json={"status": "ghosted"}).status_code == 422
    assert user_client.put(_person_url(job, ada), json={"score": 101}).status_code == 422
    no_url = completed_job(user_client, [row("No", "Url", None, position="Founder")])["id"]
    nobody = _items(user_client, no_url)[0]["id"]
    refused = user_client.put(_person_url(no_url, nobody), json={"status": "contacted"})
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "people.no_profile_url"


def test_contact_history_updates_last_contacted_and_moves_status_forward(
    user_client: TestClient, sent: list[Any]
) -> None:
    job = completed_job(user_client)["id"]
    ada = _id(user_client, job, "Ada Lovelace")
    url = _person_url(job, ada) + "/events"

    first = user_client.post(url, json={"occurred_on": "2026-12-19", "summary": "Sent a DM"})
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "contacted"
    assert first.json()["last_contacted_on"] == "2026-12-19"

    older = user_client.post(url, json={"occurred_on": "2026-12-01", "channel": "email"}).json()
    assert older["last_contacted_on"] == "2026-12-19"  # only moves forward

    reply = user_client.post(url, json={"occurred_on": "2026-12-20", "direction": "inbound"}).json()
    assert reply["status"] == "replied"
    assert [e["occurred_on"] for e in reply["events"]] == ["2026-12-20", "2026-12-19", "2026-12-01"]

    # A status the user chose is kept.
    person = user_client.get(_person_url(job, ada)).json()
    user_client.put(_person_url(job, ada), json={**_editable(person), "status": "do_not_contact"})
    after = user_client.post(url, json={"occurred_on": "2026-12-21", "direction": "inbound"}).json()
    assert after["status"] == "do_not_contact"

    # Deleting the latest contact recalculates the date from the rest.
    latest = after["events"][0]
    assert user_client.delete(f"/api/v1/people/events/{latest['id']}").status_code == 204
    assert user_client.get(_person_url(job, ada)).json()["last_contacted_on"] == "2026-12-20"
    assert user_client.delete(f"/api/v1/people/events/{latest['id']}").status_code == 404

    assert user_client.post(url, json={"occurred_on": "2026-12-19", "channel": "pigeon"}).status_code == 422


def _editable(person: dict[str, Any]) -> dict[str, Any]:
    keys = ("country", "location", "status", "score", "tags", "notes", "next_follow_up", "last_contacted_on")
    return {k: person[k] for k in keys}


def test_forget_removes_record_and_history(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    ada = _id(user_client, job, "Ada Lovelace")
    user_client.post(_person_url(job, ada) + "/events", json={"occurred_on": "2026-12-19"})
    assert user_client.delete(_person_url(job, ada)).status_code == 204
    gone = user_client.get(_person_url(job, ada)).json()
    assert gone["saved"] is False and gone["events"] == []


def test_filters_and_sorting_on_saved_details(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    today = date.today()
    details = {
        "Ada Lovelace": {"status": "replied", "country": "United Kingdom", "tags": ["AI"], "score": 90,
                         "next_follow_up": str(today - timedelta(days=1)), "notes": "x"},
        "Grace Hopper": {"status": "contacted", "country": "united kingdom", "score": 10,
                         "next_follow_up": str(today + timedelta(days=5))},
        "Alan Turing": {"status": "do_not_contact", "country": "Pakistan", "tags": ["ai", "Top 20"],
                        "next_follow_up": str(today - timedelta(days=3))},
    }  # fmt: skip
    for name, body in details.items():
        assert user_client.put(_person_url(job, _id(user_client, job, name)), json=body).status_code == 200

    def names(**params: Any) -> list[str]:
        return [i["full_name"] for i in _items(user_client, job, **params)]

    assert set(names(country=["UNITED KINGDOM"])) == {"Ada Lovelace", "Grace Hopper"}
    assert set(names(tags=["ai"])) == {"Ada Lovelace", "Alan Turing"}
    assert names(status=["replied", "contacted"], sort="name") == ["Ada Lovelace", "Grace Hopper"]
    ada_id = _id(user_client, job, "Ada Lovelace")
    not_contacted = [i for i in _items(user_client, job, status=["not_contacted"])]
    assert "Katherine Johnson" in {
        i["full_name"] for i in not_contacted
    }  # nothing saved counts as not contacted
    assert ada_id not in {i["id"] for i in not_contacted}
    assert names(follow_up_due=True) == ["Ada Lovelace"]  # Alan is do-not-contact
    assert names(has_notes=True) == ["Ada Lovelace"]
    assert names(sort="score", order="desc")[:2] == ["Ada Lovelace", "Grace Hopper"]
    assert user_client.get(f"/api/v1/jobs/{job}/connections", params={"status": ["x"]}).status_code == 422

    csv_text = user_client.get(f"/api/v1/jobs/{job}/export.csv", params={"status": ["replied"]}).text
    header, ada = (line.split(",") for line in csv_text.splitlines()[:2])
    assert ada[header.index("Country")] == "United Kingdom"
    assert ada[header.index("Status")] == "Replied"

    summary = user_client.get(f"/api/v1/jobs/{job}/people/summary").json()
    by_status = {s["key"]: s["count"] for s in summary["by_status"]}
    assert summary["with_record"] == 3
    assert by_status["replied"] == 1 and by_status["do_not_contact"] == 1
    assert sum(by_status.values()) == summary["connections"]
    assert summary["follow_ups_due"] == 1
    assert summary["tracked_not_in_file"] == 0

    options = user_client.get("/api/v1/people/options").json()
    assert options["countries"][0] == {"value": "United Kingdom", "count": 2}
    assert {t["value"].lower() for t in options["tags"]} == {"ai", "top 20"}
    assert [s["key"] for s in options["statuses"]][0] == "not_contacted"


def test_details_carry_over_to_a_newer_export(user_client: TestClient, sent: list[Any]) -> None:
    """Import as an update: a newer LinkedIn export shows everything saved for the people it still contains."""
    old = completed_job(user_client)["id"]
    ada = _id(user_client, old, "Ada Lovelace")
    user_client.put(_person_url(old, ada), json={"status": "in_conversation", "notes": "Keep warm"})
    user_client.post(_person_url(old, ada) + "/events", json={"occurred_on": "2026-12-19"})
    grace = _id(user_client, old, "Grace Hopper")
    user_client.put(_person_url(old, grace), json={"status": "contacted"})

    newer = completed_job(
        user_client,
        [
            row("Ada", "Lovelace", "ada-lovelace", company="New Co", position="CTO", connected="02 Dec 2026"),
            row("Linus", "Torvalds", "linus", company="Linux", position="Founder", connected="10 Jan 2027"),
        ],
    )["id"]
    items = {i["full_name"]: i for i in _items(user_client, newer)}
    assert items["Ada Lovelace"]["person"]["status"] == "in_conversation"
    assert items["Ada Lovelace"]["person"]["has_notes"] is True
    assert items["Ada Lovelace"]["company"] == "New Co"  # the file's own columns come from the new file
    assert items["Linus Torvalds"]["person"] is None
    new_ada = items["Ada Lovelace"]["id"]
    assert len(user_client.get(_person_url(newer, new_ada)).json()["events"]) == 1

    summary = user_client.get(f"/api/v1/jobs/{newer}/people/summary").json()
    assert summary["tracked_not_in_file"] == 1  # Grace is no longer in the newer file, and nothing was lost
    assert user_client.get(_person_url(old, grace)).json()["status"] == "contacted"

    # Deleting the old upload keeps the saved details.
    uploads = user_client.get("/api/v1/uploads").json()["items"]
    old_upload = next(u["id"] for u in uploads if u["job_id"] == old)
    assert user_client.delete(f"/api/v1/uploads/{old_upload}").status_code == 204
    assert user_client.get(_person_url(newer, new_ada)).json()["status"] == "in_conversation"


def test_import_adds_to_what_is_saved(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    ada = _id(user_client, job, "Ada Lovelace")
    user_client.put(_person_url(job, ada), json={"status": "replied", "notes": "Saved note", "tags": ["AI"]})

    result = _import(
        user_client,
        "Notes:\nSome preamble line\n"
        "Profile URL,Country,Status,Score,Tags,Notes,Follow-up on,Message sent\n"
        "https://www.linkedin.com/in/ada-lovelace,United Kingdom,Not contacted,62,Top 20,From the import,"
        "2026-12-24,hi\n"
        "https://www.linkedin.com/in/grace-hopper,United States,Sent,,,,,\n"
        "https://www.linkedin.com/in/someone-new,Germany,DNC,,,,,\n"
        "https://www.linkedin.com/in/katherine-johnson,,Not contacted,,,,,\n"
        ",Nowhere,,,,,,\n",
    )
    assert result.status_code == 200, result.text
    out = result.json()
    assert (out["rows"], out["created"], out["updated"], out["unchanged"], out["skipped"]) == (5, 2, 1, 0, 1)
    assert out["in_your_files"] == 3
    assert out["problems"] == {
        "row.no_profile_url": 1,
        "row.nothing_to_import": 1,
    }  # no empty record for Katherine
    assert out["ignored_columns"] == ["Message sent"]

    person = user_client.get(_person_url(job, ada)).json()
    assert person["status"] == "replied"  # "Not contacted" in the file doesn't undo it
    assert person["notes"] == "Saved note\nFrom the import"
    assert person["tags"] == ["AI", "Top 20"]
    assert (person["country"], person["score"], person["next_follow_up"]) == (
        "United Kingdom",
        62,
        "2026-12-24",
    )
    grace = user_client.get(_person_url(job, _id(user_client, job, "Grace Hopper"))).json()
    assert grace["status"] == "contacted"

    again = _import(
        user_client,
        "Profile URL,Country,Status,Score,Tags,Notes,Follow-up on\n"
        "https://www.linkedin.com/in/ada-lovelace,United Kingdom,Not contacted,62,Top 20,From the import,2026-12-24\n",
    ).json()
    assert (again["created"], again["updated"], again["unchanged"]) == (0, 0, 1)  # idempotent

    # The person who isn't in any file yet shows up when a later export contains them.
    later = completed_job(user_client, [row("Some", "One", "someone-new", position="Founder")])["id"]
    assert _items(user_client, later)[0]["person"]["status"] == "do_not_contact"


def test_import_refuses_unusable_files(user_client: TestClient) -> None:
    bad = _import(user_client, "Name,Country\nAda,UK\n")
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "people.no_header"
    assert _import(user_client, "", "empty.csv").status_code == 422
    assert _import(user_client, "URL,Country\nx,y\n", "people.txt").status_code == 422


def test_people_are_private_to_their_owner(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)["id"]
    ada = _id(user_client, job, "Ada Lovelace")
    event = user_client.post(_person_url(job, ada) + "/events", json={"occurred_on": "2026-12-19"}).json()
    user_client.put(_person_url(job, ada), json={"status": "replied", "country": "UK", "tags": ["secret"]})

    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(_person_url(job, ada)).status_code == 404
    assert other.put(_person_url(job, ada), json={"status": "contacted"}).status_code == 404
    assert other.delete(f"/api/v1/people/events/{event['events'][0]['id']}").status_code == 404
    assert other.get("/api/v1/people/options").json()["countries"] == []
    assert other.get("/api/v1/people/options").json()["tags"] == []

    # The other user's own copy of the same person starts empty, and their import doesn't touch the first user.
    other_job = completed_job(other)["id"]
    assert all(i["person"] is None for i in _items(other, other_job))
    _import(other, "URL,Status\nhttps://www.linkedin.com/in/ada-lovelace,Not interested\n")
    assert user_client.get(_person_url(job, ada)).json()["status"] == "replied"

    assert new_client().get("/api/v1/people/options").status_code == 401

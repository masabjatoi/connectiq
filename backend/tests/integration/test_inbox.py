"""The conversations inbox: LinkedIn chats and outreach messages as one thread per person."""

from datetime import date
from typing import Any

from fastapi.testclient import TestClient

from tests.archive_helpers import imported
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job
from tests.integration.test_contacts import _by_name

API = "/api/v1"
T = {"today": date.today().isoformat()}


def _inbox(client: TestClient, **params: Any) -> dict[str, Any]:
    r = client.get(f"{API}/inbox", params=params)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _names(page: dict[str, Any]) -> list[str]:
    return [i["name"] for i in page["items"]]


def test_threads_filters_and_search(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    imported(user_client)
    page = _inbox(user_client)
    assert _names(page) == ["Grace Hopper", "Alan Turing", "Stranger Danger", "Katherine Johnson"]
    grace = page["items"][0]
    assert grace["last_direction"] == "outbound" and grace["snippet"] == "Thanks!"
    assert (grace["sent"], grace["received"]) == (2, 1) and grace["contact_id"]
    assert page["counts"] == {"all": 4, "theirs": 1, "yours": 3, "never_answered": 1}
    assert _names(_inbox(user_client, show="theirs")) == ["Katherine Johnson"]
    assert _names(_inbox(user_client, show="never_answered")) == ["Alan Turing"]
    assert _names(_inbox(user_client, q="happy to HELP")) == ["Grace Hopper"]
    assert _names(_inbox(user_client, q="turing")) == ["Alan Turing"]
    assert _inbox(user_client, q="100%")["total"] == 0  # wildcards are plain text
    second = _inbox(user_client, page=2, page_size=3)
    assert _names(second) == ["Katherine Johnson"] and second["total"] == 4
    assert user_client.get(f"{API}/inbox", params={"show": "x"}).status_code == 422


def test_outreach_messages_join_the_persons_thread(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    imported(user_client)
    alan = _by_name(user_client)["Alan Turing"]
    log = {"contact_id": alan["id"], "purpose": "networking", "channel": "linkedin"}
    for body in ("Hello  Alan", "One more question"):  # the first is in the archive too
        r = user_client.post(f"{API}/outreach/log", params=T, json={**log, "body": body})
        assert r.status_code == 201, r.text
    page = _inbox(user_client)
    assert page["total"] == 4 and _names(page)[0] == "Alan Turing"
    thread = user_client.get(f"{API}/inbox/{alan['id']}")
    assert thread.status_code == 200, thread.text
    t = thread.json()
    assert [(m["body"], m["source"]) for m in t["messages"]] == [
        ("Hello Alan", "linkedin"),
        ("One more question", "outreach"),
    ]
    assert t["outreach_id"] and t["linkedin_url"].startswith("https://www.linkedin.com/messaging/thread/")


def test_the_inbox_is_private(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    imported(user_client)
    key = _inbox(user_client)["items"][0]["key"]
    other = new_client()
    sign_up(other, "other@example.com")
    assert _inbox(other)["total"] == 0
    assert other.get(f"{API}/inbox/{key}").status_code == 404
    assert new_client().get(f"{API}/inbox").status_code == 401

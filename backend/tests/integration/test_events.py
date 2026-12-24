"""Live updates: every change is recorded with its transaction, in order, and only its owner sees it."""

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.session import unit_of_work
from app.modules.events import service
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job

API = "/api/v1"
T = {"today": "2026-12-23"}


def _events(client: TestClient, after: int) -> list[dict[str, Any]]:
    return client.get(f"{API}/events", params={"after": after}).json()["events"]  # type: ignore[no-any-return]


def test_changes_arrive_in_order_and_only_to_their_owner(user_client: TestClient) -> None:
    post = user_client.post(f"{API}/content/posts", json={"title": "A"}).json()
    user_client.patch(f"{API}/content/posts/{post['id']}", json={"title": "B"})
    start = user_client.get(f"{API}/events").json()["last_id"]
    assert start > 0 and _events(user_client, start) == []
    task = user_client.post(f"{API}/activities", params=T, json={"kind": "task", "title": "Call"}).json()
    user_client.patch(f"{API}/activities/{task['id']}", params=T, json={"status": "completed"})
    completed_job(user_client)
    found = _events(user_client, start)
    kinds = [e["kind"] for e in found]
    assert kinds[:2] == ["activity.saved", "activity.completed"] and "import.completed" in kinds
    assert [e["id"] for e in found] == sorted(e["id"] for e in found)
    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(f"{API}/events").json()["last_id"] == 0
    assert _events(other, 1) == []


def test_changing_a_persons_value_tells_open_pages(user_client: TestClient) -> None:
    completed_job(user_client)
    person = user_client.get(f"{API}/contacts").json()["items"][0]["id"]
    start = user_client.get(f"{API}/events").json()["last_id"]
    set_country = {"field": "country", "value": "Pakistan"}
    assert user_client.post(f"{API}/contacts/{person}/facts", json=set_country).status_code == 201
    assert user_client.delete(f"{API}/contacts/{person}/fields/country").status_code == 204
    unknown = uuid.uuid4()
    assert user_client.post(f"{API}/contacts/{unknown}/facts", json=set_country).status_code == 404
    found = [(e["kind"], e["payload"]) for e in _events(user_client, start)]
    assert found == [("contact.updated", {"contact_id": person})] * 2


def test_a_change_that_failed_leaves_no_event(user_client: TestClient) -> None:
    post = user_client.post(f"{API}/content/posts", json={"title": "A"}).json()
    before = user_client.get(f"{API}/events").json()["last_id"]
    r = user_client.patch(f"{API}/content/posts/{post['id']}", json={"status": "approved"})  # needs a day
    assert r.status_code == 422
    assert user_client.get(f"{API}/events").json()["last_id"] == before


def test_the_stream_resumes_after_the_last_event_seen(
    user_client: TestClient, settings_override: Callable[..., None]
) -> None:
    settings_override(events_stream_seconds=1, events_poll_seconds=0.1)
    user_client.post(f"{API}/activities", params=T, json={"kind": "task", "title": "One"})
    seen = user_client.get(f"{API}/events").json()["last_id"]
    user_client.post(f"{API}/activities", params=T, json={"kind": "task", "title": "Two"})
    now = user_client.get(f"{API}/events").json()["last_id"]
    stream = f"{API}/events/stream"
    for query, header, expected in (
        ({}, {"Last-Event-ID": str(seen)}, 1),
        ({"after": seen}, {}, 1),  # another tab takes over the connection
        ({"after": seen}, {"Last-Event-ID": str(now)}, 0),  # reconnecting: the header is the newer position
    ):
        r = user_client.get(stream, params=query, headers=header)
        assert r.headers["content-type"].startswith("text/event-stream")
        changes = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith('data: {"id"')]
        assert [c["kind"] for c in changes] == ["activity.saved"] * expected
        assert all(c["id"] > seen for c in changes)
    assert new_client().get(f"{API}/events/stream").status_code == 401


def test_old_events_are_pruned(user_client: TestClient) -> None:
    from sqlalchemy import text

    user_client.post(f"{API}/activities", params=T, json={"kind": "task", "title": "One"})
    with unit_of_work() as db:
        db.execute(text("UPDATE app_events SET created_at = now() - interval '31 days'"))
        assert service.prune(db) == 1


def test_a_change_that_commits_late_is_not_missed(user_client: TestClient) -> None:
    from app.db.session import new_session

    owner = uuid.UUID(user_client.get(f"{API}/auth/me").json()["id"])
    slow, quick = new_session(), new_session()
    try:
        service.emit(slow, owner, "import.completed")
        slow.flush()
        service.emit(quick, owner, "activity.saved")
        quick.commit()
        seen = service.latest_id(quick, owner)
        quick.commit()
        slow.commit()
        assert [e.kind for e in service.after(quick, owner, seen)] == ["import.completed"]
        service.emit(slow, owner, "import.failed")
        slow.rollback()
        slow.commit()
        assert len(service.after(quick, owner, seen)) == 1
    finally:
        slow.close()
        quick.close()


def test_only_the_named_frontend_may_call_from_another_address(
    settings_override: Callable[..., None],
) -> None:
    from app.main import create_app

    settings_override(cors_origins=["https://app.example.com"])
    client = TestClient(create_app())
    ask = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-requested-with"}
    ok = client.options(f"{API}/auth/login", headers={"Origin": "https://app.example.com", **ask})
    assert ok.headers["access-control-allow-origin"] == "https://app.example.com"
    bad = client.options(f"{API}/auth/login", headers={"Origin": "https://evil.example", **ask})
    assert "access-control-allow-origin" not in bad.headers
    settings_override(cors_origins=["*"])
    with pytest.raises(RuntimeError):
        create_app()

"""Phase 12: Content Studio. Posts, their history, the calendar, search, assistant retrieval and suggestions.

Real PostgreSQL; the model is scripted, so nothing leaves the machine.
"""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modules.assist.provider import Reply, ToolCall, set_provider_for_tests
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job

API = "/api/v1"
TODAY = "2026-12-16"  # a Wednesday: its week is Monday 14 to Sunday 20 December
T = {"today": TODAY}


class Model:
    name = "Fake"
    model = "scripted-1"

    def __init__(self, replies: list[Reply]) -> None:
        self.replies = list(replies)
        self.seen: list[list[dict[str, Any]]] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        self.seen.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


@pytest.fixture(autouse=True)
def _no_model() -> Iterator[None]:
    set_provider_for_tests(lambda: None)
    yield
    set_provider_for_tests(None)


def _new(client: TestClient, **fields: Any) -> dict[str, Any]:
    r = client.post(f"{API}/content/posts", params=T, json={"title": "A post", **fields})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _patch(client: TestClient, post_id: str, **fields: Any) -> Any:
    return client.patch(f"{API}/content/posts/{post_id}", params=T, json=fields)


def test_a_post_keeps_every_version_and_status_change(user_client: TestClient) -> None:
    options = user_client.get(f"{API}/content/options").json()
    assert [s["key"] for s in options["statuses"]] == [
        "idea",
        "draft",
        "planned",
        "ready_for_review",
        "approved",
        "published",
        "archived",
    ]
    assert options["limit"] == 3000

    post = _new(user_client, title="  What I learned shipping a CRM  ", category="lessons")
    assert (post["title"], post["status"], post["revision"]) == ("What I learned shipping a CRM", "idea", 1)
    assert [(h["number"], h["kind"]) for h in post["history"]] == [(1, "created")]

    # Planned needs a day; nothing changes when it's refused.
    refused = _patch(user_client, post["id"], status="planned")
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "content.needs_date"
    assert user_client.get(f"{API}/content/posts/{post['id']}").json()["status"] == "idea"

    v2 = _patch(user_client, post["id"], body="First draft.\r\n\r\nSecond line.  ").json()
    assert v2["body"] == "First draft.\n\nSecond line." and v2["revision"] == 2 and v2["characters"] == 26
    v3 = _patch(user_client, post["id"], status="planned", planned_for="2026-12-18").json()
    assert v3["status"] == "planned" and v3["revision"] == 3
    change = v3["history"][0]
    assert (change["kind"], change["from_status"], change["to_status"]) == ("status", "idea", "planned")
    v4 = _patch(user_client, post["id"], body="Second draft.", revision_note="shorter").json()
    assert [h["kind"] for h in v4["history"]] == ["edited", "status", "edited", "created"]
    assert v4["history"][0]["note"] == "shorter"

    # Restoring an earlier version is itself a new version; nothing in between is lost.
    first_draft = next(h for h in v4["history"] if h["number"] == 2)
    restored = user_client.post(
        f"{API}/content/posts/{post['id']}/restore/{first_draft['id']}", params=T
    ).json()
    assert restored["body"] == "First draft.\n\nSecond line." and restored["revision"] == 5
    assert restored["history"][0]["kind"] == "restored" and len(restored["history"]) == 5

    # Saving without a change adds no version.
    assert _patch(user_client, post["id"], body="First draft.\n\nSecond line.").json()["revision"] == 5


def test_publishing_is_marked_by_you_and_recorded(user_client: TestClient) -> None:
    post = _new(user_client, body="Hello LinkedIn", status="approved", planned_for="2026-12-17")
    published = _patch(
        user_client, post["id"], status="published", published_url="https://www.linkedin.com/posts/x"
    ).json()
    assert published["published_at"] is not None and published["history"][0]["to_status"] == "published"
    assert _patch(user_client, post["id"], published_url="javascript:alert(1)").status_code == 422
    back = _patch(user_client, post["id"], status="draft").json()
    assert back["published_at"] is None  # back in the works: not out
    assert [h["to_status"] for h in back["history"] if h["kind"] == "status"] == ["draft", "published"]
    assert _patch(user_client, post["id"], body="x" * 3001).json()["over_limit"] is True


def test_calendar_overview_and_filters(user_client: TestClient) -> None:
    monday = _new(user_client, title="Monday post", body="Mon", status="planned", planned_for="2026-12-14")
    friday = _new(user_client, title="Friday post", body="Fri", status="approved", planned_for="2026-12-18")
    _new(user_client, title="Next month", status="planned", planned_for="2027-01-05", category="technical")
    idea = _new(user_client, title="An idea about remote work")
    old = _new(user_client, title="Old one", body="Was planned", status="planned", planned_for="2026-12-01")

    cal = user_client.get(
        f"{API}/content/calendar", params={**T, "start": "2026-12-14", "end": "2026-12-20"}
    ).json()
    assert len(cal["days"]) == 7
    on = {d["day"]: [p["title"] for p in d["posts"]] for d in cal["days"]}
    assert on["2026-12-14"] == ["Monday post"] and on["2026-12-18"] == ["Friday post"]
    assert [p["id"] for p in cal["unscheduled"]] == [idea["id"]]
    assert cal["counts"]["planned"] == 1 and cal["counts"]["approved"] == 1
    too_long = user_client.get(
        f"{API}/content/calendar", params={**T, "start": "2026-01-01", "end": "2026-12-31"}
    )
    assert too_long.status_code == 422

    o = user_client.get(f"{API}/content/overview", params=T).json()
    assert o["next_post"]["id"] == friday["id"]  # Monday has passed
    assert {p["id"] for p in o["overdue"]} == {monday["id"], old["id"]}
    assert all(p["overdue"] for p in o["overdue"])
    assert [p["title"] for p in o["this_week"]] == ["Monday post", "Friday post"]
    assert (o["week_start"], o["week_end"]) == ("2026-12-14", "2026-12-20")

    def titles(**params: Any) -> list[str]:
        r = user_client.get(f"{API}/content/posts", params={**T, **params})
        assert r.status_code == 200, r.text
        return sorted(p["title"] for p in r.json()["items"])

    assert titles(status="idea") == ["An idea about remote work"]
    assert titles(category="technical") == ["Next month"]
    assert titles(q="REMOTE") == ["An idea about remote work"]
    assert titles(since="2026-12-14", until="2026-12-20") == ["Friday post", "Monday post"]
    assert user_client.get(f"{API}/content/posts", params={**T, "status": "bogus"}).status_code == 422

    # Global search finds posts by their text.
    r = user_client.get(f"{API}/search", params={**T, "q": "remote work", "types": "post"})
    assert r.status_code == 200, r.text
    hits = [h for g in r.json()["groups"] for h in g["hits"]]
    assert [h["title"] for h in hits] == ["An idea about remote work"]


def test_posts_are_private(user_client: TestClient) -> None:
    post = _new(user_client, body="Mine")
    other = new_client()
    sign_up(other, "other-content@example.test")
    assert other.get(f"{API}/content/posts/{post['id']}").status_code == 404
    assert _patch(other, post["id"], title="Theirs").status_code == 404
    assert other.post(f"{API}/content/posts/{post['id']}/improve", json={}).status_code == 404
    assert other.delete(f"{API}/content/posts/{post['id']}").status_code == 404
    assert other.get(f"{API}/content/posts", params=T).json()["total"] == 0
    assert user_client.delete(f"{API}/content/posts/{post['id']}").status_code == 204
    assert user_client.get(f"{API}/content/posts/{post['id']}").status_code == 404


def test_improve_suggests_and_saves_nothing_until_you_keep_it(user_client: TestClient) -> None:
    post = _new(user_client, body="I built a CRM. It was hard. I learned things.", status="draft")
    off = user_client.post(f"{API}/content/posts/{post['id']}/improve", json={})
    assert off.status_code == 409 and off.json()["error"]["code"] == "assist.off"

    model = Model([Reply(content='"I built a CRM, and it taught me three things."')])
    set_provider_for_tests(lambda: model)
    r = user_client.post(
        f"{API}/content/posts/{post['id']}/improve", json={"instruction": "stronger opening"}
    )
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["suggestion"] == "I built a CRM, and it taught me three things."  # quotes around it removed
    assert s["original"] == "I built a CRM. It was hard. I learned things." and s["based_on_revision"] == 1
    prompt = model.seen[0]
    assert "stronger opening" in prompt[0]["content"] and "Never add facts" in prompt[0]["content"]
    assert "I built a CRM. It was hard." in prompt[1]["content"]

    unchanged = user_client.get(f"{API}/content/posts/{post['id']}").json()
    assert unchanged["body"] == "I built a CRM. It was hard. I learned things." and unchanged["revision"] == 1

    kept = _patch(user_client, post["id"], body=s["suggestion"], source="assistant").json()
    assert kept["history"][0]["kind"] == "assistant" and kept["revision"] == 2

    empty = _new(user_client, title="Only an idea")
    assert user_client.post(f"{API}/content/posts/{empty['id']}/improve", json={}).status_code == 422


def test_the_assistant_reads_the_saved_posts(user_client: TestClient) -> None:
    job = completed_job(user_client)
    _new(
        user_client,
        title="Friday post",
        body="The saved Friday text.",
        status="planned",
        planned_for="2099-12-18",
    )

    def ask(args: dict[str, Any]) -> dict[str, Any]:
        call = ToolCall(id="c1", name="linkedin_posts", arguments=json.dumps(args))
        model = Model([Reply(content=None, tool_calls=[call]), Reply(content="Done.")])
        set_provider_for_tests(lambda: model)
        r = user_client.post(
            f"{API}/jobs/{job['id']}/assist/chat", json={"messages": [{"role": "user", "content": "posts?"}]}
        )
        assert r.status_code == 200, r.text
        tool_result = next(m for m in model.seen[1] if m["role"] == "tool")
        return json.loads(tool_result["content"])  # type: ignore[no-any-return]

    assert ask({"which": "next"})["next_post"]["text"] == "The saved Friday text."
    day = ask({"which": "day", "date": "2099-12-18"})
    assert day["weekday"] == "Friday" and [p["text"] for p in day["posts"]] == ["The saved Friday text."]
    found = ask({"which": "search", "text": "friday"})
    assert found["total"] == 1 and found["posts"][0]["status"] == "Planned"
    assert "error" in ask({"which": "day"})

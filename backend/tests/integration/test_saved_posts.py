"""Saved posts filled in through a fake Bright Data: text, author, pictures, private to their owner."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import get_engine
from app.modules.career.models import SavedMedia
from app.modules.enrichment import saved_posts
from app.modules.enrichment.brightdata import ProviderError, set_source_for_tests
from app.modules.usage.models import UsageEvent
from tests.conftest import new_client, sign_up

API = "/api/v1/saved-items"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
PIC = "https://media.licdn.com/dms/image/a"


def _url(n: int) -> str:
    return f"https://www.linkedin.com/feed/update/urn:li:activity:72123456789012345{n:02d}"


RECORDS: dict[str, dict[str, Any]] = {
    _url(1): {
        "user_name": "Ann Author",
        "user_title": "Founder at Initech",
        "post_text": "We are hiring a Python engineer",
        "author_profile_pic": PIC,
        "images": [PIC + "1", PIC + "2"],
        "num_likes": 3,
    },
    _url(2): {"error": "Page not found", "error_code": "dead_page"},
}


class Fake:
    name = "Bright Data"

    def __init__(self, fail: Exception | None = None) -> None:
        self.sent: list[list[str]] = []
        self.fail = fail

    def trigger(self, urls: list[str]) -> str:
        if self.fail:
            raise self.fail
        self.sent.append(urls)
        return f"s_{len(self.sent)}"

    def progress(self, snapshot_id: str) -> str:
        return "ready"

    def download(self, snapshot_id: str) -> list[dict[str, Any]] | None:
        # A link it has no answer for is simply missing, as can happen for real.
        return [{"input": {"url": u}, **RECORDS[u]} for u in self.sent[-1] if u in RECORDS]


@pytest.fixture(autouse=True)
def _source(monkeypatch: pytest.MonkeyPatch, sent: list[Any]) -> Iterator[None]:
    set_source_for_tests(lambda: None)
    monkeypatch.setattr(saved_posts, "download", lambda url: ("image/png", PNG))
    yield
    set_source_for_tests(None)


def _save(client: TestClient, n: int, **body: Any) -> dict[str, Any]:
    r = client.post(API, json={"url": _url(n), **body})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _items(client: TestClient, **params: Any) -> dict[str, dict[str, Any]]:
    r = client.get(API, params=params)
    assert r.status_code == 200, r.text
    return {i["url"]: i for i in r.json()["items"]}


def _collect(client: TestClient, source: Fake) -> dict[str, Any]:
    set_source_for_tests(lambda: source)
    r = client.post(f"{API}/posts/collect")
    assert r.status_code == 201, r.text
    for _ in range(20):
        if saved_posts.step(uuid.UUID(r.json()["run_id"])) is None:
            return client.get(f"{API}/posts/status").json()  # type: ignore[no-any-return]
    raise AssertionError("the run never finished")


def test_posts_are_filled_in(user_client: TestClient) -> None:
    for n in (1, 2, 3):
        _save(user_client, n, **({"notes": "mine", "author": None} if n == 1 else {}))
    assert user_client.get(f"{API}/posts/status").json() == {"missing": 3, "ready": False, "run_id": None}
    refused = user_client.post(f"{API}/posts/collect")
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "saved_posts.not_set_up"

    source = Fake()
    after = _collect(user_client, source)
    assert after == {"missing": 0, "ready": True, "run_id": None}
    assert sorted(source.sent[0]) == [_url(1), _url(2), _url(3)]  # the links and nothing else
    items = _items(user_client)
    post = items[_url(1)]
    assert post["body"] == "We are hiring a Python engineer" and post["author"] == "Ann Author"
    assert post["notes"] == "mine" and post["content_status"] == "collected"
    assert post["data"]["post"]["author_headline"] == "Founder at Initech"
    assert sorted(m["role"] for m in post["media"]) == ["avatar", "image", "image"]
    # Gone from LinkedIn, or left out of the answer: the link stays, and it isn't paid for again.
    assert items[_url(2)]["content_status"] == items[_url(3)]["content_status"] == "unavailable"
    again = user_client.post(f"{API}/posts/collect")
    assert again.status_code == 422 and again.json()["error"]["code"] == "saved_posts.nothing"
    with get_engine().connect() as conn:
        assert conn.scalar(select(func.count()).select_from(UsageEvent).where(UsageEvent.kind == "post")) == 1

    assert set(_items(user_client, q="python engineer")) == {_url(1)}
    assert set(_items(user_client, q="initech")) == {_url(1)}
    assert set(_items(user_client, hiring=True)) == {_url(1)}


def test_pictures_are_private(user_client: TestClient) -> None:
    item = _save(user_client, 1)
    _collect(user_client, Fake())
    media = _items(user_client)[_url(1)]["media"][0]["id"]
    r = user_client.get(f"{API}/media/{media}")
    assert r.status_code == 200 and r.content == PNG
    assert r.headers["content-type"] == "image/png" and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"].startswith("private")
    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(f"{API}/media/{media}").status_code == 404
    assert new_client().get(f"{API}/media/{media}").status_code == 401
    assert user_client.delete(f"{API}/{item['id']}").status_code == 204
    with get_engine().connect() as conn:
        assert conn.scalar(select(func.count()).select_from(SavedMedia)) == 0


def test_a_new_post_is_looked_up_at_once(user_client: TestClient, sent: list[Any]) -> None:
    set_source_for_tests(lambda: Fake())
    _save(user_client, 1)
    assert [name for name, _ in sent] == [saved_posts.TASK]
    # While that runs, saving another one still works.
    _save(user_client, 2)
    assert len(sent) == 1
    busy = user_client.post(f"{API}/posts/collect")
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "saved_posts.busy"


def test_no_credit_stops_the_run_and_keeps_posts_for_later(user_client: TestClient) -> None:
    _save(user_client, 1)
    after = _collect(user_client, Fake(ProviderError("profiles.no_credit", "No credit left.")))
    assert after["missing"] == 1 and after["run_id"] is None

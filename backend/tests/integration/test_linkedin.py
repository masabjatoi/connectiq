"""LinkedIn's official API: connecting, permissions, and publishing each approved post exactly once.

LinkedIn is replaced by a scripted `httpx.request`, so nothing leaves the machine and no real account is touched.
"""

import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text, update

from app.db.session import get_engine, unit_of_work
from app.modules.linkedin import client as li
from app.modules.linkedin import publishing
from app.modules.linkedin.models import LinkedInAccount, LinkedInPublication
from tests.conftest import new_client, sign_up

API = "/api/v1"
SCOPES = "openid,profile,email,w_member_social"
TOKEN = "secret-access-token"
# Written out, so a changed default address fails here rather than in production.
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
API_URL = "https://api.linkedin.com"


class LinkedIn:
    """Answers like LinkedIn. `posts` holds what to answer to each new post, then 201 with a fresh id."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.posts: list[httpx.Response | Exception] = []
        self.scope = SCOPES
        self.member = "member-1"
        self.userinfo_status = 200
        self.token_status = 200
        self.token_extra: dict[str, Any] = {}

    def __call__(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        self.calls.append((method, url, kwargs))
        if url == TOKEN_URL:
            body = {"access_token": TOKEN, "expires_in": 5184000, "scope": self.scope, **self.token_extra}
            return httpx.Response(
                self.token_status, json=body if self.token_status == 200 else {"error": "x"}
            )
        if url == API_URL + li.USERINFO_PATH:
            return httpx.Response(self.userinfo_status, json={"sub": self.member, "name": "Test Member"})
        assert (method, url) == ("POST", API_URL + li.POSTS_PATH), f"unexpected call: {method} {url}"
        answer = self.posts.pop(0) if self.posts else None
        if isinstance(answer, Exception):
            raise answer
        return answer or httpx.Response(
            201, headers={"x-restli-id": f"urn:li:share:{uuid.uuid4().int % 10**12}"}
        )

    @property
    def sent_posts(self) -> list[dict[str, Any]]:
        return [k for _, url, k in self.calls if url == API_URL + li.POSTS_PATH]


@pytest.fixture
def linkedin(monkeypatch: pytest.MonkeyPatch, settings_override: Callable[..., None]) -> Iterator[LinkedIn]:
    settings_override(
        linkedin_client_id="client-id",
        linkedin_client_secret=SecretStr("client-secret"),
        token_encryption_key=SecretStr(Fernet.generate_key().decode()),
    )
    fake = LinkedIn()
    monkeypatch.setattr(httpx, "request", fake)
    yield fake


def _begin(client: TestClient) -> str:
    r = client.post(f"{API}/integrations/linkedin/connect")
    assert r.status_code == 200, r.text
    return parse_qs(urlsplit(r.json()["authorize_url"]).query)["state"][0]


def _return(client: TestClient, **params: str) -> dict[str, list[str]]:
    r = client.get(f"{API}/integrations/linkedin/callback", params=params, follow_redirects=False)
    assert r.status_code == 303
    return parse_qs(urlsplit(r.headers["location"]).query)


def _connect(client: TestClient) -> None:
    assert _return(client, state=_begin(client), code="abc") == {"linkedin": ["connected"]}


def _approved(client: TestClient, body: str = "Hello LinkedIn") -> str:
    r = client.post(
        f"{API}/content/posts",
        json={"title": "Post", "body": body, "status": "approved", "planned_for": "2026-12-24"},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _publish(client: TestClient, post_id: str, when: datetime | None = None) -> Any:
    return client.post(
        f"{API}/content/posts/{post_id}/publications",
        json={"scheduled_for": when.isoformat() if when else None},
    )


def _state(client: TestClient, post_id: str) -> dict[str, Any]:
    return client.get(f"{API}/content/posts/{post_id}/publications").json()[0]  # type: ignore[no-any-return]


def _make_due() -> None:
    with unit_of_work() as db:
        db.execute(
            update(LinkedInPublication).values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1))
        )


# --- Connecting ----------------------------------------------------------------------------------------------------


def test_not_configured_says_what_to_do(user_client: TestClient) -> None:
    h = user_client.get(f"{API}/integrations/linkedin").json()
    assert h["configured"] is False and h["account"] is None
    assert "LINKEDIN_CLIENT_ID" in h["actions"][0]
    why = {c["key"]: c["reason"] for c in h["capabilities"]}
    assert why["publish_member"] == "Available once LinkedIn is set up."
    assert "approved partners" in why["read_posts"]  # setting LinkedIn up wouldn't bring it
    assert not any(c["available"] for c in h["capabilities"])
    assert user_client.post(f"{API}/integrations/linkedin/connect").status_code == 503


def test_connecting_stores_tokens_encrypted_and_never_returns_them(
    user_client: TestClient, linkedin: LinkedIn
) -> None:
    r = user_client.post(f"{API}/integrations/linkedin/connect").json()
    query = parse_qs(urlsplit(r["authorize_url"]).query)
    assert query["scope"] == ["openid profile email w_member_social"]
    assert "client-secret" not in r["authorize_url"]
    assert _return(user_client, state=query["state"][0], code="abc") == {"linkedin": ["connected"]}

    health = user_client.get(f"{API}/integrations/linkedin")
    assert TOKEN not in health.text
    h = health.json()
    assert h["account"]["name"] == "Test Member" and h["account"]["status"] == "connected"
    available = {c["key"]: c["available"] for c in h["capabilities"]}
    assert available == {
        "identity": True,
        "email": True,
        "publish_member": True,
        "publish_organization": False,
        "read_posts": False,
        "connections": False,
        "messages": False,
    }
    with get_engine().connect() as conn:
        stored = conn.execute(text("SELECT access_token_enc FROM linkedin_accounts")).scalar_one()
    assert TOKEN not in stored


def test_a_state_works_once_and_only_for_its_owner(user_client: TestClient, linkedin: LinkedIn) -> None:
    state = _begin(user_client)
    other = new_client()
    sign_up(other, "other@example.com")
    assert _return(other, state=state, code="abc")["reason"] == ["wrong_user"]
    assert _return(user_client, state=state, code="abc")["reason"] == ["expired"]  # used up
    assert _return(user_client, state="made-up", code="abc")["reason"] == ["expired"]
    assert _return(new_client(), state=_begin(user_client), code="abc")["reason"] == ["signed_out"]
    declined = _return(user_client, state=_begin(user_client), error="user_cancelled_authorize")
    assert declined["reason"] == ["declined"]
    assert linkedin.calls == []  # none of these reached LinkedIn


def test_a_permission_linkedin_did_not_grant_is_not_available(
    user_client: TestClient, linkedin: LinkedIn
) -> None:
    linkedin.scope = "openid,profile"
    _connect(user_client)
    cap = {c["key"]: c for c in user_client.get(f"{API}/integrations/linkedin").json()["capabilities"]}
    assert (
        cap["publish_member"]["available"] is False and "w_member_social" in cap["publish_member"]["reason"]
    )
    r = _publish(user_client, _approved(user_client))
    assert r.status_code == 422 and r.json()["error"]["code"] == "linkedin.cannot_publish"


def test_disconnecting_forgets_the_token_and_cancels_what_was_scheduled(
    user_client: TestClient, linkedin: LinkedIn
) -> None:
    _connect(user_client)
    post = _approved(user_client)
    assert _publish(user_client, post, datetime.now(UTC) + timedelta(hours=1)).status_code == 201
    assert user_client.delete(f"{API}/integrations/linkedin").status_code == 204
    assert _state(user_client, post)["status"] == "cancelled"
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM linkedin_accounts")).scalar_one() == 0
    assert user_client.delete(f"{API}/integrations/linkedin").status_code == 404


def test_an_expired_token_is_renewed_when_possible_and_reported_when_not(
    user_client: TestClient, linkedin: LinkedIn
) -> None:
    linkedin.token_extra = {"refresh_token": "refresh-1", "refresh_token_expires_in": 31536000}
    _connect(user_client)
    past = datetime.now(UTC) - timedelta(minutes=1)
    with unit_of_work() as db:
        db.execute(update(LinkedInAccount).values(expires_at=past))
    assert user_client.post(f"{API}/integrations/linkedin/check").json()["account"]["status"] == "connected"
    assert any(k.get("data", {}).get("grant_type") == "refresh_token" for _, _, k in linkedin.calls)
    with unit_of_work() as db:
        db.execute(update(LinkedInAccount).values(expires_at=past, refresh_token_enc=None))
    h = user_client.post(f"{API}/integrations/linkedin/check").json()
    assert h["account"]["status"] == "expired" and any("Reconnect" in a for a in h["actions"])
    assert not any(c["available"] for c in h["capabilities"])


# --- Publishing ----------------------------------------------------------------------------------------------------


def test_only_an_approved_post_is_published_and_only_a_confirmed_one_counts(
    user_client: TestClient, linkedin: LinkedIn, sent: list[Any]
) -> None:
    _connect(user_client)
    draft = user_client.post(
        f"{API}/content/posts", json={"title": "D", "body": "x", "status": "draft"}
    ).json()
    assert _publish(user_client, draft["id"]).json()["error"]["code"] == "publication.not_approved"

    post = _approved(user_client, "Exactly this text")
    assert _publish(user_client, post).json()["status"] == "scheduled"
    assert ("linkedin.publish_due", ()) in sent  # publish now doesn't wait for the clock
    assert user_client.get(f"{API}/content/posts/{post}").json()["status"] == "approved"  # not out yet

    assert publishing.sweep()["published"] == 1
    call = linkedin.sent_posts[0]
    assert call["json"]["commentary"] == "Exactly this text"
    assert call["json"]["author"] == "urn:li:person:member-1"
    assert call["headers"]["LinkedIn-Version"] and call["headers"]["X-Restli-Protocol-Version"] == "2.0.0"
    p = _state(user_client, post)
    assert p["status"] == "published" and p["linkedin_urn"].startswith("urn:li:share:")
    detail = user_client.get(f"{API}/content/posts/{post}").json()
    assert detail["status"] == "published" and detail["published_url"] == p["published_url"]
    steps = [e["to_status"] for e in user_client.get(f"{API}/publications/{p['id']}/events").json()]
    assert steps == ["scheduled", "publishing", "published"]


def test_a_scheduled_post_waits_for_its_time(user_client: TestClient, linkedin: LinkedIn) -> None:
    _connect(user_client)
    post = _approved(user_client)
    assert _publish(user_client, post, datetime.now(UTC) - timedelta(hours=1)).status_code == 422
    assert _publish(user_client, post, datetime.now(UTC) + timedelta(hours=2)).status_code == 201
    publishing.sweep()
    assert linkedin.sent_posts == []
    _make_due()
    publishing.sweep()
    assert len(linkedin.sent_posts) == 1


def test_a_post_cannot_be_queued_twice(user_client: TestClient, linkedin: LinkedIn) -> None:
    _connect(user_client)
    post = _approved(user_client)
    later = datetime.now(UTC) + timedelta(hours=1)
    assert _publish(user_client, post, later).status_code == 201
    r = _publish(user_client, post, later)
    assert r.status_code == 409 and r.json()["error"]["code"] == "publication.already_queued"


def test_two_workers_at_once_publish_once(user_client: TestClient, linkedin: LinkedIn) -> None:
    _connect(user_client)
    for i in range(3):
        _publish(user_client, _approved(user_client, f"Post {i}"))
    barrier = threading.Barrier(4)

    def run() -> None:
        barrier.wait()
        publishing.sweep()

    workers = [threading.Thread(target=run) for _ in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert sorted(k["json"]["commentary"] for k in linkedin.sent_posts) == ["Post 0", "Post 1", "Post 2"]


@pytest.mark.parametrize(
    "answer", [httpx.Response(429, headers={"retry-after": "120"}, json={}), httpx.ConnectError("refused")]
)
def test_it_retries_only_when_linkedin_surely_did_not_take_the_post(
    user_client: TestClient, linkedin: LinkedIn, answer: Any
) -> None:
    _connect(user_client)
    post = _approved(user_client)
    _publish(user_client, post)
    linkedin.posts = [answer]
    publishing.sweep()
    p = _state(user_client, post)
    assert p["status"] == "scheduled" and p["attempts"] == 1
    assert datetime.fromisoformat(p["next_attempt_at"]) > datetime.now(UTC) + timedelta(seconds=30)
    _make_due()
    publishing.sweep()
    assert _state(user_client, post)["status"] == "published"


def test_it_gives_up_after_the_allowed_attempts(
    user_client: TestClient, linkedin: LinkedIn, settings_override: Callable[..., None]
) -> None:
    settings_override(linkedin_publish_max_attempts=2)
    _connect(user_client)
    post = _approved(user_client)
    _publish(user_client, post)
    linkedin.posts = [httpx.ConnectError("no"), httpx.ConnectError("no")]
    for _ in range(3):
        publishing.sweep()
        _make_due()
    assert _state(user_client, post)["status"] == "failed" and len(linkedin.sent_posts) == 2


@pytest.mark.parametrize(
    "answer",
    [httpx.ReadTimeout("slow"), httpx.Response(500, json={}), httpx.Response(201), httpx.ReadError("cut")],
)
def test_an_unclear_answer_is_never_retried_by_itself(
    user_client: TestClient, linkedin: LinkedIn, answer: Any
) -> None:
    _connect(user_client)
    post = _approved(user_client)
    _publish(user_client, post)
    linkedin.posts = [answer]
    publishing.sweep()
    p = _state(user_client, post)
    assert p["status"] == "needs_check"
    _make_due()
    publishing.sweep()
    assert len(linkedin.sent_posts) == 1  # it may already be on LinkedIn
    assert user_client.post(f"{API}/publications/{p['id']}/retry", json={}).status_code == 409
    assert _publish(user_client, post).status_code == 409

    r = user_client.post(f"{API}/publications/{p['id']}/check", json={"on_linkedin": False})
    assert r.json()["status"] == "failed"
    assert user_client.post(f"{API}/publications/{p['id']}/retry", json={}).json()["status"] == "scheduled"
    publishing.sweep()
    assert _state(user_client, post)["status"] == "published"


def test_confirming_a_post_is_on_linkedin_publishes_it(user_client: TestClient, linkedin: LinkedIn) -> None:
    _connect(user_client)
    post = _approved(user_client)
    _publish(user_client, post)
    linkedin.posts = [httpx.ReadTimeout("slow")]
    publishing.sweep()
    pid = _state(user_client, post)["id"]
    bad = user_client.post(
        f"{API}/publications/{pid}/check", json={"on_linkedin": True, "url": "https://evil.test/"}
    )
    assert bad.status_code == 422
    url = "https://www.linkedin.com/feed/update/urn:li:share:1/"
    ok = user_client.post(f"{API}/publications/{pid}/check", json={"on_linkedin": True, "url": url})
    assert ok.json()["status"] == "published"
    assert user_client.get(f"{API}/content/posts/{post}").json()["published_url"] == url


def test_a_worker_that_died_mid_publish_leaves_a_check_not_a_retry(
    user_client: TestClient, linkedin: LinkedIn
) -> None:
    _connect(user_client)
    post = _approved(user_client)
    _publish(user_client, post)
    with unit_of_work() as db:
        publishing.claim_due(db)
        db.execute(update(LinkedInPublication).values(started_at=datetime.now(UTC) - timedelta(minutes=11)))
    publishing.sweep()
    assert _state(user_client, post)["status"] == "needs_check" and linkedin.sent_posts == []


@pytest.mark.parametrize(("status", "account"), [(401, "expired"), (403, "connected"), (422, "connected")])
def test_a_refusal_fails_with_the_reason(
    user_client: TestClient, linkedin: LinkedIn, status: int, account: str
) -> None:
    _connect(user_client)
    post = _approved(user_client)
    _publish(user_client, post)
    linkedin.posts = [httpx.Response(status, json={"message": "Refused by LinkedIn"})]
    publishing.sweep()
    p = _state(user_client, post)
    assert p["status"] == "failed" and p["error_message"] == "Refused by LinkedIn"
    assert user_client.get(f"{API}/integrations/linkedin").json()["account"]["status"] == account


def test_a_scheduled_post_follows_its_edits(user_client: TestClient, linkedin: LinkedIn) -> None:
    _connect(user_client)
    post = _approved(user_client, "First")
    _publish(user_client, post, datetime.now(UTC) + timedelta(hours=1))
    user_client.patch(f"{API}/content/posts/{post}", json={"body": "Second"})
    assert _state(user_client, post)["commentary"] == "Second"
    user_client.patch(f"{API}/content/posts/{post}", json={"status": "draft"})
    assert _state(user_client, post)["status"] == "cancelled"
    _make_due()
    publishing.sweep()
    assert linkedin.sent_posts == []


def test_connecting_another_member_cancels_the_first_ones_queue(
    user_client: TestClient, linkedin: LinkedIn
) -> None:
    _connect(user_client)
    post = _approved(user_client)
    _publish(user_client, post, datetime.now(UTC) + timedelta(hours=1))
    linkedin.member = "member-2"
    _connect(user_client)
    assert _state(user_client, post)["status"] == "cancelled"


def test_nobody_reaches_another_users_publications(user_client: TestClient, linkedin: LinkedIn) -> None:
    _connect(user_client)
    post = _approved(user_client)
    pid = _publish(user_client, post, datetime.now(UTC) + timedelta(hours=1)).json()["id"]
    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(f"{API}/integrations/linkedin").json()["account"] is None
    assert other.get(f"{API}/publications").json()["total"] == 0
    assert other.get(f"{API}/content/posts/{post}/publications").json() == []
    assert _publish(other, post).status_code == 404
    assert other.get(f"{API}/publications/{pid}/events").status_code == 404
    for action, body in (("cancel", {}), ("retry", {}), ("check", {"on_linkedin": True})):
        assert other.post(f"{API}/publications/{pid}/{action}", json=body).status_code == 404
    assert _state(user_client, post)["status"] == "scheduled"

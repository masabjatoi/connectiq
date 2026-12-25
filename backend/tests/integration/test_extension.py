"""Pairing a browser extension, what its token can reach, and how it ends."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from app.db.session import get_engine, unit_of_work
from app.modules.extension.models import ExtensionInstallation
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job

EXT = "/api/v1/extension"


def _start(browser: TestClient) -> dict[str, Any]:
    r = browser.post(f"{EXT}/pairings", json={"name": "Chrome on Windows", "version": "1.0.0"})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _collect(browser: TestClient, p: dict[str, Any], secret: str | None = None) -> Any:
    return browser.post(f"{EXT}/pairings/{p['pairing_id']}/token", json={"secret": secret or p["secret"]})


def _pair(user: TestClient) -> TestClient:
    browser = new_client()
    p = _start(browser)
    r = user.post(f"{EXT}/pairings/{p['pairing_id']}/approve", json={"code": p["user_code"]})
    assert r.status_code == 204, r.text
    browser.headers["Authorization"] = "Bearer " + _collect(browser, p).json()["token"]
    return browser


def test_pairing_needs_approval_with_the_code_and_gives_the_token_once(user_client: TestClient) -> None:
    browser = new_client()
    p = _start(browser)
    assert p["user_code"].replace("-", "") not in p["approve_url"]
    assert _collect(browser, p).json() == {"status": "pending", "token": None, "expires_at": None}
    assert user_client.get(f"{EXT}/pairings/{p['pairing_id']}").json()["name"] == "Chrome on Windows"
    code = p["user_code"].lower().replace("-", " ")  # typed loosely is fine
    assert (
        user_client.post(f"{EXT}/pairings/{p['pairing_id']}/approve", json={"code": code}).status_code == 204
    )
    assert _collect(browser, p, "x" * 43).status_code == 404  # only the extension that asked
    token = _collect(browser, p).json()["token"]
    assert token and _collect(browser, p).status_code == 409
    with get_engine().connect() as conn:
        row = conn.execute(text("SELECT token_hash, secret_hash FROM extension_installations")).one()
    assert token not in row.token_hash and p["secret"] not in row.secret_hash


def test_guessing_the_code_ends_the_pairing(user_client: TestClient) -> None:
    p = _start(new_client())
    url = f"{EXT}/pairings/{p['pairing_id']}/approve"
    left = [
        user_client.post(url, json={"code": "0000-0000"}).json()["error"]["details"]["attempts_left"]
        for _ in range(5)
    ]
    assert left == [4, 3, 2, 1, 0]
    assert user_client.post(url, json={"code": p["user_code"]}).status_code == 404


def test_approving_needs_a_signed_in_user() -> None:
    p = _start(new_client())
    r = new_client().post(f"{EXT}/pairings/{p['pairing_id']}/approve", json={"code": p["user_code"]})
    assert r.status_code == 401


def test_an_old_pairing_request_is_refused(user_client: TestClient) -> None:
    browser = new_client()
    p = _start(browser)
    with unit_of_work() as db:
        db.execute(
            update(ExtensionInstallation).values(pairing_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    r = user_client.post(f"{EXT}/pairings/{p['pairing_id']}/approve", json={"code": p["user_code"]})
    assert r.status_code == 404 and _collect(browser, p).status_code == 404


def test_the_token_opens_only_the_extensions_api(user_client: TestClient) -> None:
    browser = _pair(user_client)
    status = browser.get(f"{EXT}/status").json()
    assert status["linkedin"] == {"configured": False, "status": None, "can_publish": False}
    assert status["overdue"] == 0 and status["next_post"] is None
    for path in (
        "/api/v1/auth/me",
        "/api/v1/contacts",
        "/api/v1/integrations/linkedin",
        f"{EXT}/installations",
    ):
        assert browser.get(path).status_code == 401, path
    assert new_client().get(f"{EXT}/status").status_code == 401
    assert user_client.get(f"{EXT}/status").status_code == 401  # and a web session isn't an extension


def test_lookup_notes_and_saved_posts_use_your_own_records(user_client: TestClient) -> None:
    completed_job(user_client)
    row = next(c for c in user_client.get("/api/v1/contacts").json()["items"] if c.get("profile_url"))
    browser = _pair(user_client)
    url = row["profile_url"] + "/?miniProfileUrn=x"
    found = browser.get(f"{EXT}/lookup", params={"profile_url": url}).json()
    assert found["found"] is True and found["contact"]["id"] == row["id"]
    unknown = browser.get(f"{EXT}/lookup", params={"profile_url": "https://www.linkedin.com/in/nobody-here"})
    assert unknown.json() == {"found": False}
    assert browser.get(f"{EXT}/lookup", params={"profile_url": "https://example.com/in/x"}).status_code == 422

    note = browser.post(f"{EXT}/notes", json={"contact_id": row["id"], "text": "Met at the meetup"})
    assert note.status_code == 201, note.text
    saved = browser.post(
        f"{EXT}/saved", json={"url": "https://www.linkedin.com/posts/someone_topic-activity-7"}
    )
    assert saved.status_code == 201, saved.text
    assert browser.post(f"{EXT}/saved", json={"url": "https://example.com/"}).status_code == 422

    other = new_client()
    sign_up(other, "other@example.com")
    stranger = _pair(other)
    assert stranger.get(f"{EXT}/lookup", params={"profile_url": url}).json() == {"found": False}
    assert stranger.post(f"{EXT}/notes", json={"contact_id": row["id"], "text": "x"}).status_code in (
        404,
        422,
    )


@pytest.mark.parametrize("how", ["revoked", "disconnected", "expired"])
def test_an_ended_pairing_stops_working_at_once(user_client: TestClient, how: str) -> None:
    browser = _pair(user_client)
    listed = user_client.get(f"{EXT}/installations").json()
    assert len(listed) == 1 and "token" not in str(listed[0]).lower()
    if how == "revoked":
        other = new_client()
        sign_up(other, "other@example.com")
        assert other.delete(f"{EXT}/installations/{listed[0]['id']}").status_code == 404
        assert user_client.delete(f"{EXT}/installations/{listed[0]['id']}").status_code == 204
    elif how == "disconnected":
        assert browser.post(f"{EXT}/disconnect").status_code == 204
    else:
        with unit_of_work() as db:
            db.execute(
                update(ExtensionInstallation).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
    r = browser.get(f"{EXT}/status")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == ("extension.expired" if how == "expired" else "extension.not_paired")


def test_pairing_requests_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.extension import service

    monkeypatch.setattr(service, "PAIRINGS_PER_HOUR", 2)
    browser = new_client()
    codes = [browser.post(f"{EXT}/pairings", json={"name": "x"}).status_code for _ in range(3)]
    assert codes == [201, 201, 429]

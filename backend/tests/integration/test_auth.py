from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import unit_of_work
from app.modules.auth.models import User, UserSession
from tests.conftest import PASSWORD, new_client, sign_up


def test_register_sets_an_httponly_strict_cookie_and_stores_only_hashes(client: TestClient) -> None:
    response = client.post("/api/v1/auth/register", json={"email": "Ada@Example.com", "password": PASSWORD})
    assert response.status_code == 201
    assert response.json()["email"] == "ada@example.com"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = client.cookies.get("connectiq_session")
    with unit_of_work() as s:
        user = s.scalars(select(User)).one()
        assert user.password_hash.startswith("$argon2id$")
        stored = s.scalars(select(UserSession)).one()
        assert token and stored.token_hash != token and len(stored.token_hash) == 64
    assert client.get("/api/v1/auth/me").json()["email"] == "ada@example.com"


def test_duplicate_email_is_refused_case_insensitively(client: TestClient) -> None:
    sign_up(client, "ada@example.com")
    response = new_client().post(
        "/api/v1/auth/register", json={"email": "ADA@example.com", "password": PASSWORD}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "auth.email_taken"


def test_weak_password_and_bad_email_are_refused(client: TestClient) -> None:
    assert (
        client.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "short"}).status_code == 422
    )
    assert (
        client.post("/api/v1/auth/register", json={"email": "nope", "password": PASSWORD}).status_code == 422
    )


def test_login_logout_and_me(client: TestClient) -> None:
    sign_up(client, "ada@example.com")
    other = new_client()
    assert other.get("/api/v1/auth/me").status_code == 401
    wrong = other.post("/api/v1/auth/login", json={"email": "ada@example.com", "password": "wrong password"})
    assert wrong.status_code == 401
    assert wrong.json()["error"]["message"] == "That email and password don't match an account."
    unknown = other.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD})
    assert unknown.json()["error"] == {**unknown.json()["error"], "code": "auth.invalid_credentials"}
    assert (
        other.post("/api/v1/auth/login", json={"email": "ADA@example.com", "password": PASSWORD}).status_code
        == 200
    )
    assert other.get("/api/v1/auth/me").status_code == 200
    token = other.cookies.get("connectiq_session")
    assert other.post("/api/v1/auth/logout").status_code == 204
    # The old token no longer works, even if a copy of the cookie is replayed.
    replay = new_client()
    replay.cookies.set("connectiq_session", token or "")
    assert replay.get("/api/v1/auth/me").status_code == 401


def test_login_is_rate_limited(client: TestClient, settings_override: Callable[..., None]) -> None:
    settings_override(login_max_attempts=3)
    sign_up(client, "ada@example.com")
    other = new_client()
    for _ in range(3):
        assert (
            other.post(
                "/api/v1/auth/login", json={"email": "ada@example.com", "password": "nope nope"}
            ).status_code
            == 401
        )
    blocked = other.post("/api/v1/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_registration_can_be_closed(client: TestClient, settings_override: Callable[..., None]) -> None:
    settings_override(allow_registration=False)
    response = client.post("/api/v1/auth/register", json={"email": "ada@example.com", "password": PASSWORD})
    assert response.status_code == 403


def test_garbage_session_cookie_is_rejected(client: TestClient) -> None:
    client.cookies.set("connectiq_session", "x" * 500)
    assert client.get("/api/v1/auth/me").status_code == 401

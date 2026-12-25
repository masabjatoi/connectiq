"""Password reset, email confirmation, account deletion and the first-time setup flag."""

import re
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update

from app import account_link
from app.config import get_settings
from app.core import email
from app.db.base import Base
from app.db.session import get_engine, unit_of_work
from app.modules.auth import deletion, links
from app.modules.auth.models import AccountToken, User, UserSession
from app.modules.enrichment.models import EnrichmentRun
from app.modules.extension.models import ExtensionInstallation
from tests.conftest import PASSWORD, new_client, sign_up
from tests.helpers import completed_job

API = "/api/v1/auth"
NEW_PASSWORD = "a brand new passphrase"
Outbox = list[tuple[str, str, str]]


@pytest.fixture
def outbox(settings_override: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> Iterator[Outbox]:
    """Email is set up, and what would be sent lands here."""
    settings_override(smtp_host="mail.example", email_from="ConnectIQ <hello@example.com>")
    mails: Outbox = []
    monkeypatch.setattr(email, "send", lambda to, subject, body: mails.append((to, subject, body)))
    yield mails


def deliver(sent: list[tuple[str, tuple[Any, ...]]]) -> None:
    """Run the queued link tasks, as the worker would."""
    for _name, args in [t for t in sent if t[0] == links.SEND_TASK]:
        links.send(uuid.UUID(args[0]), args[1])
    sent[:] = [t for t in sent if t[0] != links.SEND_TASK]


def token_in(mail: tuple[str, str, str]) -> str:
    found = re.search(r"#token=(\S+)", mail[2])
    assert found
    return found.group(1)


def test_a_new_account_gets_a_link_that_confirms_its_address_once(
    client: TestClient, sent: list[Any], outbox: Outbox
) -> None:
    me = sign_up(client, "ada@example.com")
    assert me["email_verified"] is False and me["email_ready"] is True and me["must_verify_email"] is False
    assert sent == [(links.SEND_TASK, (me["id"], "verify_email"))]  # no token in the queue
    deliver(sent)
    assert outbox[0][0] == "ada@example.com"
    assert "http://localhost:8080/verify-email#token=" in outbox[0][2]
    token = token_in(outbox[0])
    with unit_of_work() as db:
        assert db.scalars(select(AccountToken)).one().token_hash != token
    # Opened on a device that isn't signed in.
    assert new_client().post(f"{API}/verify-email", json={"token": token}).status_code == 204
    assert client.get(f"{API}/me").json()["email_verified"] is True
    again = client.post(f"{API}/verify-email", json={"token": token})
    assert again.status_code == 422 and again.json()["error"]["code"] == "auth.link_invalid"
    # Nothing left to confirm: asking again sends nothing.
    assert client.post(f"{API}/send-verification").status_code == 204
    assert sent == []


def test_a_newer_link_replaces_the_older_one(client: TestClient, sent: list[Any], outbox: Outbox) -> None:
    sign_up(client)
    deliver(sent)
    assert client.post(f"{API}/send-verification").status_code == 204
    deliver(sent)
    old, new = token_in(outbox[0]), token_in(outbox[1])
    assert client.post(f"{API}/verify-email", json={"token": old}).status_code == 422
    assert client.post(f"{API}/verify-email", json={"token": new}).status_code == 204


def test_reset_sets_the_password_and_signs_out_everywhere_else(
    client: TestClient, sent: list[Any], outbox: Outbox
) -> None:
    me = sign_up(client, "ada@example.com")
    with unit_of_work() as db:
        db.add(
            ExtensionInstallation(
                owner_id=uuid.UUID(me["id"]),
                name="Chrome",
                status="active",
                user_code_hash="x",
                secret_hash="x",
                token_hash="t",
                pairing_expires_at=datetime.now(UTC),
            )
        )
    deliver(sent)
    outbox.clear()
    stranger = new_client()
    assert stranger.post(f"{API}/forgot-password", json={"email": " ADA@example.com"}).status_code == 204
    deliver(sent)
    token = token_in(outbox[0])
    weak = stranger.post(f"{API}/reset-password", json={"token": token, "password": "short"})
    assert weak.status_code == 422
    done = stranger.post(f"{API}/reset-password", json={"token": token, "password": NEW_PASSWORD})
    assert done.status_code == 200 and done.json()["email_verified"] is True
    assert stranger.get(f"{API}/me").status_code == 200  # signed in with the new password
    assert client.get(f"{API}/me").status_code == 401  # and nowhere else
    with unit_of_work() as db:
        assert db.scalars(select(ExtensionInstallation)).one().status == "revoked"
    login = {"email": "ada@example.com", "password": PASSWORD}
    assert new_client().post(f"{API}/login", json=login).status_code == 401
    assert new_client().post(f"{API}/login", json={**login, "password": NEW_PASSWORD}).status_code == 200
    reused = stranger.post(f"{API}/reset-password", json={"token": token, "password": PASSWORD})
    assert reused.status_code == 422


def test_links_expire_and_work_only_for_their_purpose(
    client: TestClient, sent: list[Any], outbox: Outbox
) -> None:
    sign_up(client)
    deliver(sent)
    verify = token_in(outbox[0])
    wrong = client.post(f"{API}/reset-password", json={"token": verify, "password": NEW_PASSWORD})
    assert wrong.status_code == 422
    with unit_of_work() as db:
        db.execute(update(AccountToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert client.post(f"{API}/verify-email", json={"token": verify}).status_code == 422
    assert client.get(f"{API}/me").json()["email_verified"] is False


def test_forgot_password_does_not_say_whether_an_account_exists(
    client: TestClient, sent: list[Any], outbox: Outbox
) -> None:
    unknown = client.post(f"{API}/forgot-password", json={"email": "nobody@example.com"})
    assert unknown.status_code == 204
    assert [name for name, _ in sent] == [links.SEND_TASK]  # the same work as for a real account
    deliver(sent)
    assert outbox == []


def test_asking_for_links_is_limited(client: TestClient, sent: list[Any], outbox: Outbox) -> None:
    for _ in range(links.SENDS_PER_HOUR):
        assert client.post(f"{API}/forgot-password", json={"email": "ada@example.com"}).status_code == 204
    blocked = client.post(f"{API}/forgot-password", json={"email": "ADA@example.com"})
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
    assert client.post(f"{API}/forgot-password", json={"email": "eve@example.com"}).status_code == 204


def test_without_email_the_app_says_so_and_the_operator_can_make_a_link(
    client: TestClient, sent: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    me = sign_up(client, "ada@example.com")
    assert me["email_ready"] is False and sent == []
    assert client.get(f"{API}/options").json() == {"registration_open": True, "email_ready": False}
    refused = client.post(f"{API}/forgot-password", json={"email": "ada@example.com"})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "auth.email_not_set_up"
    assert account_link.main(["reset", "nobody@example.com"]) == 1
    capsys.readouterr()
    assert account_link.main(["reset", "Ada@example.com"]) == 0
    token = capsys.readouterr().out.strip().split("#token=")[1]
    done = new_client().post(f"{API}/reset-password", json={"token": token, "password": NEW_PASSWORD})
    assert done.status_code == 200


def test_confirming_can_be_required(
    client: TestClient, sent: list[Any], outbox: Outbox, settings_override: Callable[..., None]
) -> None:
    settings_override(require_verified_email=True)
    assert sign_up(client)["must_verify_email"] is True
    blocked = client.get("/api/v1/dashboard")
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "auth.email_unverified"
    assert client.get(f"{API}/me").status_code == 200
    # Without a way to send the link, nobody is locked out.
    settings_override(smtp_host=None)
    assert client.get("/api/v1/dashboard").status_code == 200
    settings_override(smtp_host="mail.example")
    deliver(sent)
    assert client.post(f"{API}/verify-email", json={"token": token_in(outbox[0])}).status_code == 204
    assert client.get("/api/v1/dashboard").status_code == 200


def test_setup_is_finished_or_brought_back(user_client: TestClient) -> None:
    assert user_client.get(f"{API}/me").json()["setup_finished"] is False
    assert user_client.put(f"{API}/setup", json={"finished": True}).json()["setup_finished"] is True
    assert user_client.get(f"{API}/me").json()["setup_finished"] is True
    assert user_client.put(f"{API}/setup", json={"finished": False}).json()["setup_finished"] is False


def _rows_of(owner: uuid.UUID) -> dict[str, int]:
    """How many rows each table holds for this owner, in every table that has one."""
    found: dict[str, int] = {}
    with get_engine().connect() as conn:
        for table in Base.metadata.sorted_tables:
            for name in ("owner_id", "user_id"):
                if name in table.c:
                    n = conn.scalar(select(func.count()).select_from(table).where(table.c[name] == owner))
                    if n:
                        found[table.name] = n
    return found


def test_deleting_an_account_removes_everything_it_owns_and_nothing_else(
    client: TestClient, sent: list[Any]
) -> None:
    owners: list[uuid.UUID] = []
    clients = [client, new_client()]
    for i, c in enumerate(clients):
        owners.append(uuid.UUID(sign_up(c, f"user{i}@example.com")["id"]))
        completed_job(c)
        assert c.post("/api/v1/activities?today=2026-12-26", json={"kind": "task", "title": "Hi"}).is_success
    with unit_of_work() as db:
        db.add(EnrichmentRun(owner_id=owners[0], kind="company_research", item_ids=[], total=0))
    kept = _rows_of(owners[1])
    assert {"contacts", "connections", "activities", "user_sessions"} <= set(kept)
    sent.clear()

    wrong = client.post(f"{API}/delete-account", json={"password": "not my password"})
    assert wrong.status_code == 403 and wrong.json()["error"]["code"] == "auth.wrong_password"
    assert client.get(f"{API}/me").status_code == 200
    assert deletion.run(owners[0]) is False  # nobody asked: nothing happens

    asked = client.post(f"{API}/delete-account", json={"password": PASSWORD})
    assert asked.status_code == 202
    assert sent == [(deletion.TASK, (str(owners[0]),))]
    # Closed at once, before the worker gets to it.
    assert client.get(f"{API}/me").status_code == 401
    login = {"email": "user0@example.com", "password": PASSWORD}
    assert new_client().post(f"{API}/login", json=login).status_code == 401
    with unit_of_work() as db:
        assert db.scalars(select(EnrichmentRun.status)).one() == "stopped"

    assert deletion.run(owners[0]) is True
    assert _rows_of(owners[0]) == {}
    assert _rows_of(owners[1]) == kept
    assert deletion.run(owners[0]) is False  # delivered twice: harmless
    assert sign_up(new_client(), "user0@example.com")["setup_finished"] is False  # the address is free again


def test_every_owned_table_is_deleted_with_the_account() -> None:
    """A new table must follow its owner, or an account's data would outlive it."""
    with get_engine().connect() as conn:
        rules = dict(
            conn.execute(
                text(
                    "SELECT conrelid::regclass::text, confdeltype::text FROM pg_constraint"
                    " WHERE contype = 'f' AND confrelid = 'users'::regclass"
                )
            )
            .tuples()
            .all()
        )
    assert set(rules.values()) == {"c"}
    owned = {t.name for t in Base.metadata.sorted_tables if "owner_id" in t.c or "user_id" in t.c}
    assert owned == set(rules)


def test_the_sweep_sends_a_lost_deletion_again_and_forgets_old_links(
    client: TestClient, sent: list[Any]
) -> None:
    owner = uuid.UUID(sign_up(client)["id"])
    long_ago = datetime.now(UTC) - timedelta(days=30)
    with unit_of_work() as db:
        db.add(AccountToken(user_id=owner, purpose="verify_email", token_hash="old", expires_at=long_ago))
    assert deletion.sweep() == 0 and sent == []
    with unit_of_work() as db:
        assert db.scalar(select(func.count()).select_from(AccountToken)) == 0
        db.execute(update(User).values(deletion_requested_at=long_ago))
    assert deletion.sweep() == 1
    assert sent == [(deletion.TASK, (str(owner),))]


def test_guessing_the_password_to_delete_is_limited(
    client: TestClient, settings_override: Callable[..., None]
) -> None:
    settings_override(login_max_attempts=2)
    sign_up(client)
    for _ in range(2):
        assert client.post(f"{API}/delete-account", json={"password": "nope"}).status_code == 403
    assert client.post(f"{API}/delete-account", json={"password": PASSWORD}).status_code == 429
    with unit_of_work() as db:
        assert db.scalars(select(User)).one().deletion_requested_at is None
        assert db.scalars(select(UserSession)).one().revoked_at is None


def test_the_link_uses_the_configured_address_not_the_request(
    client: TestClient, sent: list[Any], outbox: Outbox, settings_override: Callable[..., None]
) -> None:
    settings_override(app_base_url="https://crm.example/")
    sign_up(client, "ada@example.com")
    client.post(f"{API}/forgot-password", json={"email": "ada@example.com"}, headers={"Host": "evil.example"})
    deliver(sent)
    assert all("https://crm.example/" in body and "evil" not in body for _, _, body in outbox)
    assert get_settings().app_base_url == "https://crm.example/"

"""Phase 7: LinkedIn archive import, matching by profile URL, the review queue, and message history."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import get_engine
from app.modules.archive.models import ArchiveFile, Conversation, ConversationParticipant, Invitation, Message
from app.modules.contacts.models import Contact
from tests.archive_helpers import (
    EXTRA,
    MESSAGES,
    apply,
    archive,
    imported,
    upload_archive,
)
from tests.conftest import new_client, sign_up
from tests.helpers import SAMPLE_ROWS, completed_job, row

API = "/api/v1"


def _count(model: Any) -> int:
    with get_engine().connect() as conn:
        return int(conn.execute(select(func.count()).select_from(model)).scalar_one())


def _contact(client: TestClient, name: str) -> dict[str, Any]:
    items = client.get(f"{API}/contacts", params={"q": name, "page_size": 50}).json()["items"]
    return next(c for c in items if c["full_name"] == name)


def _reviews(client: TestClient, status: str = "open") -> list[dict[str, Any]]:
    r = client.get(f"{API}/match-reviews", params={"status": status, "page_size": 100})
    assert r.status_code == 200, r.text
    return r.json()["items"]  # type: ignore[no-any-return]


def _review(client: TestClient, name: str) -> dict[str, Any]:
    return next(r for r in _reviews(client) if r["display_name"] == name)


# ---------------------------------------------------------------- preview


def test_preview_counts_and_writes_nothing(user_client: TestClient) -> None:
    completed_job(user_client)
    up = upload_archive(user_client, archive())
    assert up.status_code == 201, up.text
    body = up.json()
    assert body["status"] == "previewed" and body["owner_detected"]
    m = body["preview"]["messages"]
    assert m["messages"] == 7 and m["new_messages"] == 7
    assert m["conversations"] == 4
    assert m["sent_by_you"] == 4 and m["received"] == 3
    assert m["people_with_url"] == 3  # Grace, Alan, the stranger
    assert m["matched_contacts"] == 2 and m["not_connections"] == 1
    assert m["conversations_without_url"] == 1
    assert m["to_review"] == 2  # the stranger, and Katherine (no URL)
    assert m["name_suggestions"] == 1  # Katherine's name matches exactly one contact
    inv = body["preview"]["invitations"]
    assert inv["invitations"] == 3 and inv["sent_by_you"] == 2 and inv["received"] == 1
    assert inv["matched_contacts"] == 2 and inv["not_connections"] == 1 and inv["with_note"] == 1
    assert body["preview"]["later"] == [
        {"file": "Saved_Items.csv", "rows": 2, "what": "saved posts (Phase 10)"}
    ]
    assert body["preview"]["ignored_files"] == 1  # Profile.csv
    # Nothing imported yet.
    assert _count(Message) == 0 and _count(Conversation) == 0 and _count(Invitation) == 0
    assert _contact(user_client, "Grace Hopper")["messages_sent"] == 0


def test_same_archive_twice_is_one_import(user_client: TestClient) -> None:
    first = upload_archive(user_client, archive())
    second = upload_archive(user_client, archive())
    assert first.status_code == 201 and second.status_code == 200
    assert second.json()["id"] == first.json()["id"] and second.json()["duplicate"]
    assert len(user_client.get(f"{API}/archive-imports").json()) == 1


def test_refuses_what_is_not_a_linkedin_archive(user_client: TestClient) -> None:
    r = upload_archive(user_client, b"not a zip at all")
    assert r.status_code == 422 and r.json()["error"]["code"] == "archive.not_zip"
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("holiday.jpg", b"\xff\xd8")
    r = upload_archive(user_client, buf.getvalue())
    assert r.status_code == 422 and r.json()["error"]["code"] == "archive.not_linkedin"


def test_archive_whose_owner_cannot_be_told_is_refused(user_client: TestClient) -> None:
    from tests.archive_helpers import ALAN, GRACE, msg

    # Two people who are each in only half the conversations, and no invitations.
    data = archive(
        messages=[
            msg("a", GRACE, ALAN, "2026-01-01 00:00:00 UTC", "x"),
            msg(
                "b",
                ("Pat", "https://www.linkedin.com/in/pat"),
                ("Lee", "https://www.linkedin.com/in/lee"),
                "2026-01-02 00:00:00 UTC",
                "y",
            ),
        ],
        invitations=[],
    )
    r = upload_archive(user_client, data)
    assert r.status_code == 422 and r.json()["error"]["code"] == "archive.owner_unknown"


def test_upload_size_limit(user_client: TestClient, settings_override: Any) -> None:
    settings_override(max_archive_mb=0)
    r = upload_archive(user_client, archive())
    assert r.status_code in (413, 422)


# ---------------------------------------------------------------- apply


def test_apply_links_by_profile_url_and_queues_the_rest(user_client: TestClient) -> None:
    completed_job(user_client)
    result = imported(user_client)
    assert result["status"] == "applied"
    assert result["result"]["messages"] == {
        "messages_added": 7,
        "conversations": 4,
        "people_linked": 2,
        "sent_to_review": 2,
    }
    assert result["result"]["invitations"] == {"invitations_added": 3, "linked": 2, "not_connections": 1}
    assert _count(ArchiveFile) == 0  # raw files are not kept once applied

    grace = _contact(user_client, "Grace Hopper")
    assert grace["messages_sent"] == 2 and grace["messages_received"] == 1
    assert grace["last_message_at"].startswith("2026-10-03")
    alan = _contact(user_client, "Alan Turing")
    assert alan["messages_sent"] == 1 and alan["messages_received"] == 0

    # Never linked by name: Katherine's conversation waits for review with her as a suggestion.
    kath = _contact(user_client, "Katherine Johnson")
    assert kath["messages_sent"] == 0 and kath["messages_received"] == 0
    review = _review(user_client, "Katherine Johnson")
    assert review["reason"] == "no_profile_url"
    assert [c["contact_id"] for c in review["candidates"]] == [kath["id"]]
    stranger = _review(user_client, "Stranger Danger")
    assert stranger["reason"] == "not_a_connection"
    assert stranger["profile_url"] == "https://www.linkedin.com/in/stranger-x"

    history = user_client.get(f"{API}/contacts/{grace['id']}/history").json()
    assert [m["direction"] for m in history["conversations"][0]["messages"]] == [
        "outbound",
        "inbound",
        "outbound",
    ]
    assert history["last_reply_at"].startswith("2026-10-02")
    assert [i["direction"] for i in history["invitations"]] == ["outgoing"]

    # Filters and sort on the contacts list.
    with_msgs = user_client.get(f"{API}/contacts", params={"has_messages": True}).json()["items"]
    assert {c["full_name"] for c in with_msgs} == {"Grace Hopper", "Alan Turing"}
    replied = user_client.get(f"{API}/contacts", params={"replied": True}).json()["items"]
    assert [c["full_name"] for c in replied] == ["Grace Hopper"]
    by_last = user_client.get(
        f"{API}/contacts", params={"sort": "last_message", "order": "desc", "page_size": 2}
    ).json()["items"]
    assert by_last[0]["full_name"] == "Grace Hopper"


def test_applying_again_changes_nothing(user_client: TestClient) -> None:
    completed_job(user_client)
    first = imported(user_client)
    again = apply(user_client, first["id"])
    assert again.status_code == 200 and again.json()["result"] == first["result"]
    counts = (_count(Message), _count(Conversation), _count(ConversationParticipant), _count(Invitation))
    # A newer archive with everything from the old one plus one new message adds only that message.
    newer = imported(user_client, archive(messages=[*MESSAGES, EXTRA]))
    assert newer["result"]["messages"]["messages_added"] == 1
    assert newer["result"]["messages"]["sent_to_review"] == 0
    assert newer["result"]["invitations"]["invitations_added"] == 0
    assert (_count(Message), _count(Conversation), _count(ConversationParticipant), _count(Invitation)) == (
        counts[0] + 1,
        *counts[1:],
    )
    assert len(_reviews(user_client)) == 2
    alan = _contact(user_client, "Alan Turing")
    assert alan["messages_received"] == 1  # the new reply counts


def test_discard_before_applying(user_client: TestClient) -> None:
    up = upload_archive(user_client, archive()).json()
    assert user_client.delete(f"{API}/archive-imports/{up['id']}").status_code == 204
    assert _count(ArchiveFile) == 0
    r = apply(user_client, up["id"])
    assert r.status_code == 409
    # Uploading it again previews it again.
    again = upload_archive(user_client, archive())
    assert again.status_code == 201 and again.json()["status"] == "previewed"


def test_applied_import_cannot_be_discarded(user_client: TestClient) -> None:
    done = imported(user_client)
    assert user_client.delete(f"{API}/archive-imports/{done['id']}").status_code == 409


# ---------------------------------------------------------------- re-match after a newer connections export


def test_new_connections_import_links_waiting_people(user_client: TestClient) -> None:
    completed_job(user_client)
    imported(user_client)
    assert _review(user_client, "Stranger Danger")["status"] == "open"
    completed_job(
        user_client, [*SAMPLE_ROWS, row("Stranger", "Danger", "stranger-x", "", "Acme", "Recruiter")]
    )
    stranger = _contact(user_client, "Stranger Danger")
    assert stranger["messages_sent"] == 1 and stranger["messages_received"] == 1
    linked = _reviews(user_client, "linked")
    assert [(r["display_name"], r["resolved_by"]) for r in linked] == [("Stranger Danger", "auto")]
    history = user_client.get(f"{API}/contacts/{stranger['id']}/history").json()
    assert len(history["conversations"]) == 1 and len(history["invitations"]) == 1


# ---------------------------------------------------------------- review queue


def test_review_link_dismiss_and_create(user_client: TestClient) -> None:
    completed_job(user_client)
    imported(user_client)
    kath = _contact(user_client, "Katherine Johnson")
    r = user_client.post(
        f"{API}/match-reviews/{_review(user_client, 'Katherine Johnson')['id']}/resolve",
        json={"action": "link", "contact_id": kath["id"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "linked" and r.json()["resolved_by"] == "user"
    kath = _contact(user_client, "Katherine Johnson")
    assert kath["messages_received"] == 1 and kath["messages_sent"] == 0
    # A resolved item can't be resolved again.
    again = user_client.post(f"{API}/match-reviews/{r.json()['id']}/resolve", json={"action": "dismiss"})
    assert again.status_code == 409

    stranger_review = _review(user_client, "Stranger Danger")
    created = user_client.post(
        f"{API}/match-reviews/{stranger_review['id']}/resolve", json={"action": "create"}
    )
    assert created.status_code == 200, created.text
    assert created.json()["status"] == "created"
    stranger = _contact(user_client, "Stranger Danger")
    assert stranger["profile_url"] == "https://www.linkedin.com/in/stranger-x"
    assert stranger["messages_sent"] == 1 and stranger["messages_received"] == 1
    assert _reviews(user_client) == []
    with get_engine().connect() as conn:
        linked_inv = conn.execute(
            select(func.count()).select_from(Invitation).where(Invitation.contact_id.is_not(None))
        ).scalar_one()
    assert linked_inv == 3  # the stranger's invitation followed them


def test_create_needs_a_profile_url_and_link_needs_a_contact(user_client: TestClient) -> None:
    completed_job(user_client)
    imported(user_client)
    review = _review(user_client, "Katherine Johnson")
    r = user_client.post(f"{API}/match-reviews/{review['id']}/resolve", json={"action": "create"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "review.no_profile_url"
    r = user_client.post(f"{API}/match-reviews/{review['id']}/resolve", json={"action": "link"})
    assert r.status_code == 422
    r = user_client.post(f"{API}/match-reviews/{review['id']}/resolve", json={"action": "dismiss"})
    assert r.status_code == 200 and r.json()["status"] == "dismissed"


# ---------------------------------------------------------------- connections inside the archive


def test_connections_in_the_archive(user_client: TestClient, sent: list[Any]) -> None:
    # The same Connections.csv you already imported: recognized, not imported twice.
    completed_job(user_client)
    same = upload_archive(user_client, archive(connections=SAMPLE_ROWS)).json()
    assert same["preview"]["connections"]["already_imported"] is True
    done = apply(user_client, same["id"]).json()
    assert done["result"]["connections"] == {"status": "already_imported"}

    # A different export goes through the normal import (a processing job), unless you say not to.
    other = new_client()
    sign_up(other, "second@example.com")
    data = archive(connections=[*SAMPLE_ROWS, row("New", "Person", "new-person")])
    preview = upload_archive(other, data).json()["preview"]["connections"]
    assert preview["already_imported"] is False and preview["new_contacts"] == 7
    assert preview["duplicate_rows"] == 1 and preview["rows_without_url"] == 1
    skipped = imported(other, data, import_connections=False)
    assert skipped["result"]["connections"] == {"status": "skipped"}

    third = new_client()
    sign_up(third, "third@example.com")
    started = imported(third, data)
    assert started["result"]["connections"]["status"] == "processing"
    assert any(name == "jobs.process" for name, _ in sent)


# ---------------------------------------------------------------- ownership and dashboard


def test_other_accounts_see_nothing(user_client: TestClient) -> None:
    completed_job(user_client)
    done = imported(user_client)
    grace = _contact(user_client, "Grace Hopper")
    review = _review(user_client, "Stranger Danger")

    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(f"{API}/archive-imports/{done['id']}").status_code == 404
    assert apply(other, done["id"]).status_code == 404
    assert other.delete(f"{API}/archive-imports/{done['id']}").status_code == 404
    assert other.get(f"{API}/archive-imports").json() == []
    assert other.get(f"{API}/match-reviews").json()["items"] == []
    assert (
        other.post(f"{API}/match-reviews/{review['id']}/resolve", json={"action": "dismiss"}).status_code
        == 404
    )
    assert other.get(f"{API}/contacts/{grace['id']}/history").status_code == 404
    # Linking to someone else's contact is refused too.
    mine = new_client()
    sign_up(mine, "mine@example.com")
    completed_job(mine)
    imported(mine)
    theirs = _review(mine, "Katherine Johnson")
    r = mine.post(
        f"{API}/match-reviews/{theirs['id']}/resolve", json={"action": "link", "contact_id": grace["id"]}
    )
    assert r.status_code == 404


def test_dashboard_counts_match_the_database(user_client: TestClient) -> None:
    completed_job(user_client)
    imported(user_client)
    d = user_client.get(f"{API}/dashboard").json()["messages"]
    with get_engine().connect() as conn:
        sent = conn.execute(select(func.count()).where(Message.direction == "outbound")).scalar_one()
        people = conn.execute(select(func.count()).where(Contact.last_message_at.is_not(None))).scalar_one()
    assert d["messages_sent"] == sent == 4
    assert d["messages_received"] == 3
    assert d["conversations"] == 4
    assert d["people_messaged"] == people == 2
    assert d["people_who_replied"] == 1
    assert d["invitations_sent"] == 2 and d["invitations_received"] == 1
    assert d["to_review"] == 2

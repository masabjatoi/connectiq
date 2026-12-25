"""Phase 9: outreach records, approval-bound drafts, logging sent messages and replies, follow-ups."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.session import get_engine
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row
from tests.integration.test_contacts import _by_name, _count

API = "/api/v1"
TODAY = date.today()
T = {"today": TODAY.isoformat()}

PEOPLE = [
    row("Fiona", "Founder", "fiona-founder", "", "Acme", "Co-founder & CEO", "01 Mar 2021"),
    row(
        "Rita",
        "Recruiter",
        "rita-recruiter",
        "rita@globex.example",
        "Globex",
        "Senior Technical Recruiter",
        "01 Jun 2026",
    ),
]


def _ids(client: TestClient) -> dict[str, str]:
    job = completed_job(client, PEOPLE)
    return {"_job": job["id"], **{name: c["id"] for name, c in _by_name(client).items()}}


def _create(client: TestClient, contact_id: str, **body: Any) -> dict[str, Any]:
    r = client.post(f"{API}/outreach", params=T, json={"contact_id": contact_id, "purpose": "job", **body})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _get(client: TestClient, oid: str) -> dict[str, Any]:
    r = client.get(f"{API}/outreach/{oid}", params=T)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _write(client: TestClient, o: dict[str, Any], body: str) -> str:
    """Replace the template draft with your own words; returns the message id."""
    draft = next(m for m in o["messages"] if m["state"] == "draft")
    r = client.put(f"{API}/outreach/{o['id']}/messages/{draft['id']}", json={"body": body})
    assert r.status_code == 200, r.text
    return draft["id"]  # type: ignore[no-any-return]


def _send(client: TestClient, oid: str, mid: str, when: datetime | None = None) -> Any:
    assert client.post(f"{API}/outreach/{oid}/messages/{mid}/approve").status_code == 200
    body = {"sent_at": when.isoformat()} if when else {}
    return client.post(f"{API}/outreach/{oid}/messages/{mid}/sent", json=body)


def test_draft_needs_approval_and_placeholders_filled(user_client: TestClient, sent: list[Any]) -> None:
    ids = _ids(user_client)
    o = _create(user_client, ids["Rita Recruiter"])
    assert o["status"] == "awaiting_approval" and o["purpose_label"] == "Job opportunity"
    draft = o["messages"][0]
    assert draft["state"] == "draft" and draft["source"] == "template"
    assert draft["body"].startswith("Hi Rita,") and "Globex" in draft["body"] and "[" in draft["body"]

    # No duplicate open outreach for the same person and purpose; a different purpose is fine.
    dup = user_client.post(
        f"{API}/outreach", params=T, json={"contact_id": ids["Rita Recruiter"], "purpose": "job"}
    )
    assert dup.status_code == 409 and dup.json()["error"]["details"]["outreach_id"] == o["id"]
    assert (
        user_client.post(
            f"{API}/outreach", params=T, json={"contact_id": ids["Rita Recruiter"], "purpose": "referral"}
        ).status_code
        == 201
    )

    # A template with [brackets] left in can't be approved, and nothing unapproved can be marked as sent.
    refused = user_client.post(f"{API}/outreach/{o['id']}/messages/{draft['id']}/approve")
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "outreach.placeholders"
    early = user_client.post(f"{API}/outreach/{o['id']}/messages/{draft['id']}/sent", json={})
    assert early.status_code == 409 and early.json()["error"]["code"] == "outreach.not_approved"

    _write(user_client, o, "Hi Rita, I'm a backend engineer looking for remote roles. Could we talk?")
    assert _get(user_client, o["id"])["messages"][0]["source"] == "manual"
    ok = user_client.post(f"{API}/outreach/{o['id']}/messages/{draft['id']}/approve")
    assert ok.status_code == 200 and ok.json()["state"] == "approved"
    assert _get(user_client, o["id"])["status"] == "draft_ready"

    # Editing an approved draft takes the approval away.
    user_client.put(f"{API}/outreach/{o['id']}/messages/{draft['id']}", json={"body": "Hi Rita, edited."})
    again = _get(user_client, o["id"])
    assert again["status"] == "awaiting_approval" and again["messages"][0]["state"] == "draft"


def test_sent_reply_and_history(user_client: TestClient, sent: list[Any]) -> None:
    ids = _ids(user_client)
    o = _create(user_client, ids["Rita Recruiter"])
    mid = _write(user_client, o, "Hi Rita, I'm looking for remote backend roles. Open to a chat?")
    when = datetime.now(UTC) - timedelta(days=1)
    r = _send(user_client, o["id"], mid, when)
    assert r.status_code == 200, r.text
    after = _get(user_client, o["id"])
    assert after["status"] == "awaiting_response" and after["follow_up_count"] == 0
    assert after["next_follow_up_on"] is None and after["unanswered"] is True  # nothing is scheduled for you
    # The contact history (Phase 5) has it, and the person is now "contacted".
    assert _count("SELECT count(*) FROM contact_events WHERE direction = 'outbound'") == 1
    assert _count("SELECT count(*) FROM people WHERE status = 'contacted'") == 1

    # A sent message can't be edited or deleted.
    assert user_client.put(f"{API}/outreach/{o['id']}/messages/{mid}", json={"body": "x"}).status_code == 409
    assert user_client.delete(f"{API}/outreach/{o['id']}/messages/{mid}").status_code == 409

    reply = user_client.post(
        f"{API}/outreach/{o['id']}/replies", json={"body": "Happy to talk next week.", "response": "positive"}
    )
    assert reply.status_code == 201, reply.text
    done = _get(user_client, o["id"])
    assert (
        done["status"] == "interested"
        and done["next_follow_up_on"] is None
        and done["response"] == "positive"
    )
    assert [m["state"] for m in done["messages"]] == ["sent", "received"]
    assert _count("SELECT count(*) FROM people WHERE status = 'replied'") == 1
    # Something was exchanged: it can be closed, not deleted.
    assert user_client.delete(f"{API}/outreach/{o['id']}").status_code == 409

    dash = user_client.get(f"{API}/dashboard", params=T).json()["outreach"]
    assert dash["outreach_messages_sent"] == 1 and dash["outreach_replies"] == 1
    assert dash["outreach_people_contacted"] == 1 and dash["response_rate"] == 1.0


def test_writing_again_needs_a_reason(user_client: TestClient, sent: list[Any]) -> None:
    ids = _ids(user_client)
    o = _create(user_client, ids["Fiona Founder"], purpose="collaboration")
    mid = _write(user_client, o, "Hi Fiona, which part of onboarding takes your team longest?")
    _send(user_client, o["id"], mid, datetime.now(UTC) - timedelta(days=60))
    quiet = _get(user_client, o["id"])
    assert quiet["effective_status"] == "awaiting_response" and quiet["next_step"].startswith("Nothing to do")
    fu = user_client.get(f"{API}/follow-ups", params=T).json()
    assert not fu["overdue"] and not fu["today"] and not fu["upcoming"]

    # No draft, no date and no new outreach while they haven't answered, unless you say why.
    refused = user_client.post(f"{API}/outreach/{o['id']}/drafts", params=T, json={"body": "Any news?"})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "outreach.unanswered"
    other = {"contact_id": ids["Fiona Founder"], "purpose": "job"}
    again = user_client.post(f"{API}/outreach", params=T, json=other)
    assert again.status_code == 409 and again.json()["error"]["code"] == "outreach.unanswered"
    patch = f"{API}/outreach/{o['id']}"
    dated = user_client.patch(patch, params=T, json={"next_follow_up_on": TODAY.isoformat()})
    assert dated.status_code == 422 and dated.json()["error"]["code"] == "outreach.follow_up_reason"

    reason = "Her talk last week answered my question"
    planned = user_client.patch(
        patch, params=T, json={"next_follow_up_on": TODAY.isoformat(), "follow_up_reason": reason}
    )
    assert planned.status_code == 200, planned.text
    assert planned.json()["effective_status"] == "follow_up_due" and reason in planned.json()["next_step"]
    listed = user_client.get(f"{API}/outreach", params={**T, "status": "follow_up_due"}).json()
    assert listed["total"] == 1 and listed["counts"]["follow_up_due"] == 1
    fu = user_client.get(f"{API}/follow-ups", params=T).json()
    assert [f["outreach_id"] for f in fu["today"]] == [o["id"]]

    draft = user_client.post(f"{API}/outreach/{o['id']}/drafts", params=T, json={}).json()
    assert reason in draft["body"]
    r = user_client.put(
        f"{API}/outreach/{o['id']}/messages/{draft['id']}", json={"body": "Hi Fiona, your talk helped."}
    )
    assert r.status_code == 200
    _send(user_client, o["id"], draft["id"])
    later = _get(user_client, o["id"])
    # The reason is used up: a third message would need another one.
    assert later["follow_up_count"] == 1 and later["follow_up_reason"] is None
    assert later["next_follow_up_on"] is None and later["effective_status"] == "awaiting_response"


def test_clearing_a_plan_to_write_again(user_client: TestClient, sent: list[Any]) -> None:
    ids = _ids(user_client)
    o = _create(user_client, ids["Rita Recruiter"])
    patch = f"{API}/outreach/{o['id']}"
    plan = {"next_follow_up_on": TODAY.isoformat(), "follow_up_reason": "Role opens"}
    assert user_client.patch(patch, params=T, json=plan).status_code == 200
    # Moving the date keeps the reason; clearing the date clears both.
    moved = user_client.patch(
        patch, params=T, json={"next_follow_up_on": (TODAY + timedelta(days=9)).isoformat()}
    )
    assert moved.status_code == 200 and moved.json()["follow_up_reason"] == "Role opens"
    cleared = user_client.patch(patch, params=T, json={"clear_follow_up": True}).json()
    assert cleared["next_follow_up_on"] is None and cleared["follow_up_reason"] is None


def test_do_not_contact_blocks_outreach(user_client: TestClient, sent: list[Any]) -> None:
    ids = _ids(user_client)
    o = _create(user_client, ids["Fiona Founder"])
    r = user_client.patch(f"{API}/outreach/{o['id']}", params=T, json={"status": "do_not_contact"})
    assert r.status_code == 200 and r.json()["status"] == "do_not_contact" and r.json()["closed_at"]
    assert _count("SELECT count(*) FROM people WHERE status = 'do_not_contact'") == 1
    again = user_client.post(
        f"{API}/outreach", params=T, json={"contact_id": ids["Fiona Founder"], "purpose": "job"}
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "outreach.do_not_contact"
    # Statuses that follow from the workflow can't be set by hand.
    other = _create(user_client, ids["Rita Recruiter"])
    assert (
        user_client.patch(
            f"{API}/outreach/{other['id']}", params=T, json={"status": "draft_ready"}
        ).status_code
        == 422
    )


def test_reply_detected_from_archive_and_saved_dates(user_client: TestClient, sent: list[Any]) -> None:
    ids = _ids(user_client)
    o = _create(user_client, ids["Rita Recruiter"])
    mid = _write(user_client, o, "Hi Rita, quick question about roles at Globex.")
    _send(user_client, o["id"], mid, datetime.now(UTC) - timedelta(days=2))
    # The archive later shows a message from Rita.
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "UPDATE contacts SET last_reply_at = now(), last_message_at = now(), messages_received = 1 "
                "WHERE id = :id"
            ),
            {"id": ids["Rita Recruiter"]},
        )
    assert _get(user_client, o["id"])["reply_detected_at"] is not None
    fu = user_client.get(f"{API}/follow-ups", params=T).json()
    assert [f["kind"] for f in fu["reply_detected"]] == ["reply_detected"]

    # A follow-up date saved on a person (Phase 5) shows up too.
    job_id = ids["_job"]
    items = user_client.get(f"{API}/jobs/{job_id}/connections", params={"page_size": 50}).json()["items"]
    fiona = next(i["id"] for i in items if i["full_name"] == "Fiona Founder")
    saved = user_client.put(
        f"{API}/jobs/{job_id}/connections/{fiona}/person",
        json={"status": "to_contact", "next_follow_up": TODAY.isoformat()},
    )
    assert saved.status_code == 200, saved.text
    fu = user_client.get(f"{API}/follow-ups", params=T).json()
    assert [f["kind"] for f in fu["today"]] == ["saved_date"]


def test_outreach_is_private(user_client: TestClient, sent: list[Any]) -> None:
    ids = _ids(user_client)
    o = _create(user_client, ids["Rita Recruiter"])
    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(f"{API}/outreach/{o['id']}", params=T).status_code == 404
    assert other.get(f"{API}/outreach", params=T).json()["total"] == 0
    assert (
        other.post(
            f"{API}/outreach", params=T, json={"contact_id": ids["Rita Recruiter"], "purpose": "job"}
        ).status_code
        == 404
    )
    mid = o["messages"][0]["id"]
    assert other.post(f"{API}/outreach/{o['id']}/messages/{mid}/approve").status_code == 404

"""Phase 11: activities, logging emails and messages into outreach, the work view, the activity log, the report,
global search and the assistant's activity tool. Real PostgreSQL, made-up people only."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app.modules.assist.provider import Reply, ToolCall, set_provider_for_tests
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row
from tests.integration.test_contacts import _by_name

API = "/api/v1"
TODAY_D = date.today()
TODAY = TODAY_D.isoformat()
YESTERDAY = (TODAY_D - timedelta(days=1)).isoformat()
T = {"today": TODAY}


def _people(client: TestClient) -> dict[str, Any]:
    job = completed_job(
        client,
        [
            row("Rita", "Recruiter", "rita-r", "", "Globex", "Technical Recruiter"),
            row("Fay", "Founder", "fay-f", "", "Initech", "Founder & CEO"),
        ],
    )
    return {**_by_name(client), "_job": job["id"]}


def _act(client: TestClient, **body: Any) -> Any:
    return client.post(f"{API}/activities", params=T, json=body)


# --- Activities --------------------------------------------------------------------------------------------------


def test_activity_rules(user_client: TestClient) -> None:
    people = _people(user_client)
    rita = people["Rita Recruiter"]

    task = _act(user_client, title="Prepare  system design notes", contact_id=rita["id"], due_on=YESTERDAY)
    assert task.status_code == 201, task.text
    t = task.json()
    assert t["status"] == "planned" and t["overdue"] is True and t["contact"]["name"] == "Rita Recruiter"

    # The same open task about the same person, written slightly differently, is a duplicate.
    dup = _act(user_client, title="prepare system design notes ", contact_id=rita["id"])
    assert dup.status_code == 409 and dup.json()["error"]["details"]["activity_id"] == t["id"]
    # About someone else, or once the first is done, it is not.
    assert _act(user_client, title="Prepare system design notes").status_code == 201
    done = user_client.patch(f"{API}/activities/{t['id']}", params=T, json={"status": "completed"}).json()
    assert done["completed_at"] and done["occurred_at"] and done["overdue"] is False
    assert _act(user_client, title="Prepare system design notes", contact_id=rita["id"]).status_code == 201

    # Something you log (a call) has already happened; a note too.
    call = _act(user_client, kind="call", title="Intro call", contact_id=rita["id"]).json()
    assert call["status"] == "completed" and call["occurred_at"]
    note = _act(
        user_client, kind="note", title="Globex hires remote in Q1", company_id=rita["company_id"]
    ).json()
    assert note["status"] == "completed" and note["company"]["id"] == rita["company_id"]

    # Emails with a contact belong in their outreach thread; with someone else, here.
    wrong = _act(user_client, kind="email", title="Sent CV", contact_id=rita["id"])
    assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "activity.use_outreach"
    other = _act(user_client, kind="email", title="Sent CV", with_name="Sam at Hooli", direction="outbound")
    assert other.status_code == 201 and other.json()["with_name"] == "Sam at Hooli"

    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    assert _act(user_client, kind="meeting", title="Coffee", occurred_at=future).status_code == 422
    assert _act(user_client, title="   ").status_code == 422

    # Follow-up due is computed from the date, and filterable.
    waiting = _act(
        user_client, title="Hear back on referral", status="waiting", follow_up_on=YESTERDAY
    ).json()
    assert waiting["unified_status"] == "follow_up_due"
    due = user_client.get(f"{API}/activities", params={**T, "status": "follow_up_due"}).json()
    assert [a["id"] for a in due["items"]] == [waiting["id"]]
    still_waiting = user_client.get(f"{API}/activities", params={**T, "status": "waiting"}).json()
    assert still_waiting["total"] == 0
    by_person = user_client.get(f"{API}/activities", params={**T, "contact_id": rita["id"]}).json()
    assert by_person["total"] == 3
    found = user_client.get(f"{API}/activities", params={**T, "q": "remote in q1"}).json()
    assert [a["id"] for a in found["items"]] == [note["id"]]

    assert user_client.delete(f"{API}/activities/{note['id']}").status_code == 204
    assert user_client.get(f"{API}/activities/{note['id']}", params=T).status_code == 404


# --- Emails and messages go into outreach --------------------------------------------------------------------------


def test_logging_messages_reuses_the_open_outreach(user_client: TestClient) -> None:
    fay = _people(user_client)["Fay Founder"]
    body = {
        "contact_id": fay["id"],
        "purpose": "job",
        "channel": "email",
        "subject": "Hello",
        "body": "Hi Fay",
    }
    first = user_client.post(f"{API}/outreach/log", params=T, json=body)
    assert first.status_code == 201, first.text
    o = first.json()
    assert o["status"] == "awaiting_response" and o["channel"] == "email"
    assert o["next_follow_up_on"] is None
    sent = [m for m in o["messages"] if m["state"] == "sent"]
    assert len(sent) == 1 and sent[0]["approved_at"] and sent[0]["subject"] == "Hello"

    # A second email for the same purpose lands in the same thread. Nothing is ever scheduled by itself.
    again = user_client.post(f"{API}/outreach/log", params=T, json={**body, "body": "Following up"}).json()
    assert again["id"] == o["id"] and again["follow_up_count"] == 1
    assert again["next_follow_up_on"] is None

    reply = user_client.post(
        f"{API}/outreach/log",
        params=T,
        json={**body, "direction": "inbound", "body": "Let's talk", "response": "positive"},
    ).json()
    assert reply["id"] == o["id"] and reply["status"] == "interested" and reply["next_follow_up_on"] is None

    # A different purpose is a different conversation.
    dm = user_client.post(
        f"{API}/outreach/log",
        params=T,
        json={"contact_id": fay["id"], "purpose": "networking", "channel": "linkedin", "body": "Congrats!"},
    ).json()
    assert dm["id"] != o["id"] and dm["channel"] == "linkedin"

    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert (
        user_client.post(f"{API}/outreach/log", params=T, json={**body, "occurred_at": future}).status_code
        == 422
    )


# --- Work view, activity log, report -------------------------------------------------------------------------------


def _setup_work(client: TestClient) -> dict[str, Any]:
    people = _people(client)
    rita, fay = people["Rita Recruiter"], people["Fay Founder"]
    overdue_task = _act(
        client, title="Send portfolio", contact_id=rita["id"], due_on=YESTERDAY, priority="high"
    )
    planned = _act(client, title="Update resume summary")
    emailed = client.post(
        f"{API}/outreach/log",
        params=T,
        json={
            "contact_id": rita["id"],
            "purpose": "job",
            "channel": "email",
            "body": "Applying for the role",
        },
    ).json()
    applied = client.post(
        f"{API}/opportunities",
        params=T,
        json={
            "title": "Backend Engineer",
            "company_name": "Globex",
            "status": "applied",
            "applied_on": TODAY,
        },
    ).json()
    interviewing = client.post(
        f"{API}/opportunities",
        params=T,
        json={
            "title": "Platform Engineer",
            "company_name": "Initech",
            "contact_id": fay["id"],
            "next_action": "Send take-home",
            "next_action_on": YESTERDAY,
        },
    ).json()
    stage = client.post(
        f"{API}/opportunities/{interviewing['id']}/stages",
        params=T,
        json={"name": "Founder chat", "scheduled_at": datetime.now(UTC).isoformat()},
    )
    assert stage.status_code == 201, stage.text
    found = client.post(
        f"{API}/opportunities", params=T, json={"title": "Data Engineer", "company_name": "Hooli"}
    )
    assert found.status_code == 201, found.text
    saved = client.post(f"{API}/saved-items", json={"kind": "note", "title": "Initech raised a seed round"})
    assert saved.status_code == 201, saved.text
    return {
        "rita": rita,
        "fay": fay,
        "task": overdue_task.json(),
        "planned": planned.json(),
        "outreach": emailed,
        "applied": applied,
        "interviewing": interviewing,
        "job": people["_job"],
    }


def test_work_view_spans_activities_outreach_and_opportunities(user_client: TestClient) -> None:
    s = _setup_work(user_client)
    work = user_client.get(f"{API}/work", params=T)
    assert work.status_code == 200, work.text
    sections = {x["key"]: x for x in work.json()["sections"]}
    overdue = {(i["source"], i["id"]) for i in sections["overdue"]["items"]}
    assert ("activity", s["task"]["id"]) in overdue
    assert ("opportunity", s["interviewing"]["id"]) in overdue
    item = next(i for i in sections["overdue"]["items"] if i["id"] == s["interviewing"]["id"])
    assert item["status"] == "follow_up_due" and item["title"].startswith("Send take-home")
    # A message you sent just waits: it never turns into a task by itself.
    assert s["outreach"]["id"] in {i["id"] for i in sections["waiting"]["items"]}
    assert s["outreach"]["id"] not in {i["id"] for i in sections["upcoming"]["items"]}
    assert s["applied"]["id"] in {i["id"] for i in sections["waiting"]["items"]}
    assert s["planned"]["id"] in {i["id"] for i in sections["planned"]["items"]}
    assert sections["today"]["total"] == 0


def test_activity_log_merges_sources_without_duplicates(user_client: TestClient) -> None:
    s = _setup_work(user_client)
    _act(user_client, kind="call", title="Call with Rita", contact_id=s["rita"]["id"])

    log = user_client.get(f"{API}/activity-log", params=T)
    assert log.status_code == 200, log.text
    entries = log.json()["items"]
    sources = [e["source"] for e in entries]
    assert {"activity", "message", "applied", "found", "stage", "saved"} <= set(sources)
    # The email is mirrored into the contact history (Phase 5); the log shows it once.
    assert "history" not in sources
    assert sum(1 for e in entries if e["contact_id"] == s["rita"]["id"] and e["source"] == "message") == 1
    ats = [e["at"] for e in entries]
    assert ats == sorted(ats, reverse=True)

    only_rita = user_client.get(f"{API}/activity-log", params={**T, "contact_id": s["rita"]["id"]}).json()
    assert {e["contact_id"] for e in only_rita["items"]} == {s["rita"]["id"]}
    calls = user_client.get(
        f"{API}/activity-log", params={**T, "sources": "activity", "q": "call with"}
    ).json()
    assert [e["title"] for e in calls["items"]] == ["Call with Rita"]
    stages = user_client.get(
        f"{API}/activity-log", params={**T, "opportunity_id": s["interviewing"]["id"], "sources": "stage"}
    ).json()
    assert [e["kind_label"] for e in stages["items"]] == ["Interview"]

    assert user_client.get(f"{API}/activity-log", params={**T, "sources": "nope"}).status_code == 422
    too_long = {**T, "since": "2020-01-01", "until": TODAY}
    assert user_client.get(f"{API}/activity-log", params=too_long).status_code == 422


def test_report_answers_the_usual_questions(user_client: TestClient) -> None:
    s = _setup_work(user_client)
    _act(user_client, kind="email", title="Sent CV", with_name="Sam at Hooli", direction="outbound")
    _act(user_client, title="Book a mock interview", status="completed")

    r = user_client.get(f"{API}/activity/report", params={**T, "period": "this_week"})
    assert r.status_code == 200, r.text
    rep = r.json()
    names = {c["name"] for c in rep["contacted"]}
    assert {"Rita Recruiter", "Sam at Hooli"} <= names
    # An interview stage moves an opportunity to Interviewing and dates the application.
    assert {a["company"] for a in rep["applied_in_period"]} == {"Globex", "Initech"}
    assert {a["company"] for a in rep["applied_all"]} == {"Globex", "Initech"}
    assert s["outreach"]["id"] in {i["id"] for i in rep["waiting"]}
    assert s["applied"]["id"] in {i["id"] for i in rep["waiting"]}
    assert {i["id"] for i in rep["overdue"]} >= {s["task"]["id"], s["interviewing"]["id"]}
    titles = {e["title"] for e in rep["completed"]}
    assert "Book a mock interview" in titles and "Backend Engineer, Globex" in titles
    assert rep["next_steps"][0]["id"] in {s["task"]["id"], s["interviewing"]["id"]}
    assert user_client.get(f"{API}/activity/report", params={**T, "period": "forever"}).status_code == 422


# --- Global search -------------------------------------------------------------------------------------------------


def test_global_search(user_client: TestClient) -> None:
    s = _setup_work(user_client)
    _act(user_client, kind="note", title="Salary range", details="Globex pays well for platform roles")

    def find(q: str, **params: Any) -> dict[str, Any]:
        r = user_client.get(f"{API}/search", params={**T, "q": q, **params})
        assert r.status_code == 200, r.text
        return {g["type"]: g for g in r.json()["groups"]}

    g = find("globex")
    assert g["contact"]["hits"][0]["title"] == "Rita Recruiter"
    assert g["company"]["hits"][0]["title"] == "Globex"
    assert g["opportunity"]["hits"][0]["id"] == s["applied"]["id"]
    assert "pays well" in (g["activity"]["hits"][0]["snippet"] or "")

    # Message text is searched, and the hit is the conversation.
    conv = find("applying for the role")["outreach"]
    assert conv["total"] == 1 and conv["hits"][0]["id"] == s["outreach"]["id"]
    assert "Applying for the role" in conv["hits"][0]["snippet"]

    assert find("seed round")["saved"]["total"] == 1
    # A status filter keeps only records that have one.
    due = find("send", status="follow_up_due")
    assert set(due) <= {"outreach", "activity", "opportunity"}
    # A task past its due date is overdue, not a follow-up; the opportunity's next action is.
    assert {h["id"] for grp in due.values() for h in grp["hits"]} == {s["interviewing"]["id"]}
    only = find("globex", types="opportunity")
    assert list(only) == ["opportunity"]

    assert user_client.get(f"{API}/search", params={**T, "q": "a"}).status_code == 422
    assert user_client.get(f"{API}/search", params={**T, "q": "ab", "types": "x"}).status_code == 422
    # LIKE wildcards are matched literally.
    assert all(grp["total"] == 0 for grp in find("%_").values())


# --- Privacy -------------------------------------------------------------------------------------------------------


def test_activity_is_private(user_client: TestClient) -> None:
    s = _setup_work(user_client)
    other = new_client()
    sign_up(other, "other-activity@example.com")
    tid = s["task"]["id"]
    assert other.get(f"{API}/activities/{tid}", params=T).status_code == 404
    assert other.patch(f"{API}/activities/{tid}", params=T, json={"status": "completed"}).status_code == 404
    assert other.delete(f"{API}/activities/{tid}").status_code == 404
    # Linking to someone else's records is refused as if they didn't exist.
    assert (
        other.post(
            f"{API}/activities", params=T, json={"title": "x", "contact_id": s["rita"]["id"]}
        ).status_code
        == 404
    )
    assert (
        other.post(
            f"{API}/outreach/log", params=T, json={"contact_id": s["rita"]["id"], "body": "hi"}
        ).status_code
        == 404
    )
    sections = other.get(f"{API}/work", params=T).json()["sections"]
    assert all(x["total"] == 0 for x in sections)
    assert other.get(f"{API}/activity-log", params=T).json()["total"] == 0
    groups = other.get(f"{API}/search", params={**T, "q": "globex"}).json()["groups"]
    assert all(g["total"] == 0 for g in groups)
    rep = other.get(f"{API}/activity/report", params=T).json()
    assert rep["contacted"] == [] and rep["applied_all"] == [] and rep["overdue"] == []


# --- The assistant -------------------------------------------------------------------------------------------------


class _Model:
    name = "Fake"
    model = "scripted-1"

    def __init__(self, replies: list[Reply]) -> None:
        self.replies = replies
        self.seen: list[list[dict[str, Any]]] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        self.seen.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


def test_assistant_reads_activity_without_message_text(user_client: TestClient) -> None:
    s = _setup_work(user_client)
    job = s["job"]
    model = _Model(
        [
            Reply(
                content=None, tool_calls=[ToolCall("a", "my_activity", json.dumps({"period": "this_week"}))]
            ),
            Reply("You emailed Rita Recruiter."),
        ]
    )
    set_provider_for_tests(lambda: model)
    try:
        r = user_client.post(
            f"{API}/jobs/{job}/assist/chat",
            json={"messages": [{"role": "user", "content": "Who did I email this week?"}]},
        )
    finally:
        set_provider_for_tests(None)
    assert r.status_code == 200, r.text
    tool = next(m for m in model.seen[1] if m["role"] == "tool")
    result = json.loads(tool["content"])
    assert [c["name"] for c in result["emailed_or_messaged"]] == ["Rita Recruiter"]
    assert {a["company"] for a in result["all_applications"]} == {"Globex", "Initech"}
    assert {i["what"] for i in result["overdue"]} >= {"Send portfolio"}
    # Names, titles and dates, never what was written.
    assert "Applying for the role" not in tool["content"]
    assert r.json()["steps"][0]["summary"] == "Read your activity (this week)"

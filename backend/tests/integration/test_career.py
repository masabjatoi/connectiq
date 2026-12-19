"""Phase 10: opportunities and applications, interview stages, resumes, saved items, the archive's jobs and saved
posts, ranking feedback and evaluation, AI usage and analytics. Real PostgreSQL, made-up people only."""

from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import get_engine
from app.modules.assist.provider import Reply, set_provider_for_tests
from app.modules.career.models import Opportunity, ResumeVersion, SavedItem
from app.modules.usage.models import UsageEvent
from tests.archive_helpers import apply, archive, table, upload_archive
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row
from tests.integration.test_contacts import _by_name

API = "/api/v1"
TODAY = date.today().isoformat()
JOB = "https://www.linkedin.com/jobs/view/4123456789/"


def _count(model: Any, *where: Any) -> int:
    with get_engine().connect() as conn:
        return int(conn.execute(select(func.count()).select_from(model).where(*where)).scalar() or 0)


def _opp(client: TestClient, **body: Any) -> Any:
    return client.post(f"{API}/opportunities", params={"today": TODAY}, json=body)


def _list(client: TestClient, **params: Any) -> dict[str, Any]:
    r = client.get(f"{API}/opportunities", params={"today": TODAY, **params})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


# --- Opportunities and applications -----------------------------------------------------------------------------


def test_application_lifecycle_and_shared_company(user_client: TestClient) -> None:
    completed_job(user_client, [row("Rita", "Recruiter", "rita-r", "", "Globex", "Technical Recruiter")])
    rita = _by_name(user_client)["Rita Recruiter"]
    resume = user_client.post(f"{API}/resumes", json={"name": "Backend 2026", "is_default": True})
    assert resume.status_code == 201, resume.text

    created = _opp(
        user_client,
        title="Senior Backend Engineer",
        company_name="  Globex ",
        contact_id=rita["id"],
        source_url=JOB,
        work_arrangement="remote",
    )
    assert created.status_code == 201, created.text
    o = created.json()
    assert o["status"] == "saved" and o["discovered_on"] == TODAY and o["kind"] == "job"
    # The company is the one Rita's contact record already uses, not a copy.
    assert o["company"]["id"] == rita["company_id"] and o["contact"]["name"] == "Rita Recruiter"

    # The same LinkedIn job written another way is a duplicate.
    dup = _opp(
        user_client,
        title="Again",
        source_url="https://linkedin.com/jobs/view/senior-backend-4123456789?trk=x",
    )
    assert dup.status_code == 409 and dup.json()["error"]["details"]["opportunity_id"] == o["id"]

    applied = user_client.patch(
        f"{API}/opportunities/{o['id']}",
        params={"today": TODAY},
        json={
            "status": "applied",
            "application_method": "referral",
            "resume_version_id": resume.json()["id"],
            "next_action": "Ask Rita for an update",
            "next_action_on": (date.today() - timedelta(days=1)).isoformat(),
        },
    ).json()
    assert applied["applied_on"] == TODAY and applied["resume"]["name"] == "Backend 2026"
    assert applied["overdue"] is True

    stage = user_client.post(
        f"{API}/opportunities/{o['id']}/stages", params={"today": TODAY}, json={"name": "Recruiter screen"}
    )
    assert stage.status_code == 201, stage.text
    full = user_client.get(f"{API}/opportunities/{o['id']}", params={"today": TODAY}).json()
    assert full["status"] == "interviewing" and [s["name"] for s in full["stages"]] == ["Recruiter screen"]

    # Outreach about this opportunity is linked to it.
    out = user_client.post(
        f"{API}/outreach",
        params={"today": TODAY},
        json={
            "contact_id": rita["id"],
            "purpose": "referral",
            "opportunity_id": o["id"],
            "with_draft": False,
        },
    )
    assert out.status_code == 201, out.text
    assert out.json()["opportunity_id"] == o["id"]
    assert _list(user_client)["items"][0]["outreach_count"] == 1
    linked = user_client.get(f"{API}/outreach", params={"today": TODAY, "opportunity_id": o["id"]}).json()
    assert linked["total"] == 1

    assert _list(user_client, applied=True)["total"] == 1
    assert _list(user_client, q="globex")["total"] == 1 and _list(user_client, q="nothing")["total"] == 0
    assert _list(user_client)["counts"] == {"interviewing": 1}

    closed = user_client.patch(
        f"{API}/opportunities/{o['id']}", params={"today": TODAY}, json={"status": "rejected"}
    ).json()
    assert closed["overdue"] is False and _list(user_client, open_only=True)["total"] == 0

    dash = user_client.get(f"{API}/dashboard", params={"today": TODAY}).json()["career"]
    assert dash["opportunities"] == 1 and dash["applications"] == 1 and dash["open"] == 0

    # Deleting the resume keeps the application; its resume becomes unknown.
    assert user_client.delete(f"{API}/resumes/{resume.json()['id']}").status_code == 204
    assert user_client.get(f"{API}/opportunities/{o['id']}", params={"today": TODAY}).json()["resume"] is None


def test_input_rules(user_client: TestClient) -> None:
    assert _opp(user_client, title="  ").status_code == 422
    assert _opp(user_client, title="X", source_url="javascript:alert(1)").status_code == 422
    assert _opp(user_client, title="X", status="hired").status_code == 422
    user_client.post(f"{API}/resumes", json={"name": "Main"})
    assert user_client.post(f"{API}/resumes", json={"name": "main "}).status_code == 409
    first = user_client.post(f"{API}/resumes", json={"name": "A", "is_default": True}).json()
    user_client.post(f"{API}/resumes", json={"name": "B", "is_default": True})
    defaults = [r["name"] for r in user_client.get(f"{API}/resumes").json() if r["is_default"]]
    assert defaults == ["B"] and first["id"]


def test_saved_items(user_client: TestClient) -> None:
    completed_job(user_client, [row("Ann", "Author", "ann-a", "", "Initech", "Founder")])
    ann = _by_name(user_client)["Ann Author"]
    post = "https://www.linkedin.com/feed/update/urn:li:activity:7212345678901234567/"
    r = user_client.post(
        f"{API}/saved-items",
        json={"url": post, "title": "Hiring thread", "contact_id": ann["id"], "notes": "Reply"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["contact"]["name"] == "Ann Author" and r.json()["kind"] == "post"
    other_form = "https://www.linkedin.com/posts/ann-author_hiring-activity-7212345678901234567-AbCd"
    dup = user_client.post(f"{API}/saved-items", json={"url": other_form})
    assert dup.status_code == 409 and dup.json()["error"]["details"]["item_id"] == r.json()["id"]
    assert user_client.post(f"{API}/saved-items", json={}).status_code == 422
    found = user_client.get(f"{API}/saved-items", params={"q": "hiring"}).json()
    assert found["total"] == 1
    assert user_client.get(f"{API}/saved-items", params={"contact_id": ann["id"]}).json()["total"] == 1
    note = user_client.post(
        f"{API}/saved-items", json={"kind": "research", "title": "Initech", "notes": "Remote OK"}
    )
    assert note.status_code == 201
    dash = user_client.get(f"{API}/dashboard", params={"today": TODAY}).json()["research"]
    assert dash["saved_items"] == 2 and dash["saved_posts"] == 1 and dash["research_notes"] == 1
    assert dash["saved_unread"] == 0


def test_other_accounts_see_nothing(user_client: TestClient) -> None:
    o = _opp(user_client, title="Mine").json()
    item = user_client.post(f"{API}/saved-items", json={"title": "Mine"}).json()
    resume = user_client.post(f"{API}/resumes", json={"name": "Mine"}).json()
    other = new_client()
    sign_up(other, "other-career@example.com")
    assert other.get(f"{API}/opportunities/{o['id']}", params={"today": TODAY}).status_code == 404
    assert other.patch(f"{API}/opportunities/{o['id']}", params={"today": TODAY}, json={}).status_code == 404
    assert other.delete(f"{API}/saved-items/{item['id']}").status_code == 404
    assert other.patch(f"{API}/resumes/{resume['id']}", json={"name": "x"}).status_code == 404
    assert _opp(other, title="x", resume_version_id=resume["id"]).status_code == 404
    assert other.get(f"{API}/opportunities", params={"today": TODAY}).json()["total"] == 0
    assert other.get(f"{API}/saved-items").json()["total"] == 0


# --- From the LinkedIn archive ----------------------------------------------------------------------------------

APPS = table(
    [
        "Application Date",
        "Contact Email",
        "Contact Phone Number",
        "Company Name",
        "Job Title",
        "Job Url",
        "Resume Name",
    ],
    [
        [
            "11/20/26, 9:05 AM",
            "me@private.example",
            "+1 555",
            "Globex",
            "Backend Engineer",
            JOB,
            "cv-backend.pdf",
        ],
        [
            "10/02/26, 4:40 PM",
            "me@private.example",
            "",
            "Initech",
            "Platform Engineer",
            "https://www.linkedin.com/jobs/view/4000000001/",
            "cv-backend.pdf",
        ],
    ],
)
SAVED_JOBS = table(
    ["Saved Date", "Job Url", "Job Title", "Company Name"],
    [
        ["11/18/26, 8:00 AM", JOB, "Backend Engineer", "Globex"],  # also applied: one record
        ["11/19/26, 8:00 AM", "https://www.linkedin.com/jobs/view/4000000002/", "Data Engineer", "Hooli"],
    ],
)
POSTS = table(
    ["savedItem", "CreatedTime"],
    [
        ["https://www.linkedin.com/feed/update/urn:li:activity:7200000000000000001", "2026-11-01 10:00:00"],
        ["https://www.linkedin.com/feed/update/urn:li:activity:7200000000000000002", "2026-11-02 10:00:00"],
    ],
)


def _career_archive() -> bytes:
    return archive(
        extra={"Jobs/Job Applications.csv": APPS, "Jobs/Saved Jobs.csv": SAVED_JOBS, "Saved_Items.csv": POSTS}
    )


def test_archive_jobs_and_saved_posts(user_client: TestClient) -> None:
    # Tracked by hand first: left exactly as it is.
    mine = _opp(
        user_client, title="My own notes", source_url="https://www.linkedin.com/jobs/view/4000000002"
    ).json()
    up = upload_archive(user_client, _career_archive())
    assert up.status_code == 201, up.text
    c = up.json()["preview"]["career"]
    assert c["applications"] == 2 and c["new_applications"] == 2
    assert c["saved_jobs"] == 1 and c["new_saved_jobs"] == 0 and c["saved_also_applied"] == 1
    assert c["saved_posts"] == 2 and c["new_saved_posts"] == 2 and c["new_resumes"] == 1
    assert _count(Opportunity) == 1  # the preview writes nothing

    done = apply(user_client, up.json()["id"])
    assert done.status_code == 200, done.text
    assert done.json()["result"]["career"] == {
        "applications_added": 2,
        "saved_jobs_added": 0,
        "saved_posts_added": 2,
        "already_tracked": 1,
    }
    apps = _list(user_client, applied=True)["items"]
    assert {a["title"] for a in apps} == {"Backend Engineer", "Platform Engineer"}
    backend = next(a for a in apps if a["title"] == "Backend Engineer")
    assert backend["applied_on"] == "2026-11-20" and backend["source"] == "linkedin_archive"
    assert backend["resume"]["name"] == "cv-backend.pdf" and backend["application_method"] == "linkedin"
    kept = user_client.get(f"{API}/opportunities/{mine['id']}", params={"today": TODAY}).json()
    assert kept["title"] == "My own notes" and kept["source"] == "manual"
    assert _count(ResumeVersion) == 1 and _count(SavedItem) == 2
    # Your own email and phone from the file are not stored anywhere.
    with get_engine().connect() as conn:
        dump = " ".join(str(r) for r in conn.execute(select(Opportunity.__table__)).all())
    assert "private.example" not in dump and "+1 555" not in dump

    # The same archive again adds nothing.
    again = upload_archive(user_client, _career_archive())
    assert again.status_code == 200 and again.json()["status"] == "applied"
    assert _count(Opportunity) == 3 and _count(SavedItem) == 2


def test_an_applied_archive_reopens_for_files_it_could_not_read_before(user_client: TestClient) -> None:
    up = upload_archive(user_client, _career_archive())
    apply(user_client, up.json()["id"])
    # As if the archive had been applied before Phase 10: its career rows are gone.
    with get_engine().begin() as conn:
        conn.execute(Opportunity.__table__.delete())
        conn.execute(SavedItem.__table__.delete())
    again = upload_archive(user_client, _career_archive())
    assert (
        again.json()["status"] == "previewed" and again.json()["preview"]["career"]["new_applications"] == 2
    )
    res = apply(user_client, again.json()["id"]).json()
    assert res["result"]["career"]["applications_added"] == 2 and "previous" in res["result"]
    assert res["result"]["messages"]["messages_added"] == 0  # messages were imported the first time


# --- Ranking feedback and evaluation ----------------------------------------------------------------------------


def test_feedback_and_evaluation(user_client: TestClient) -> None:
    from tests.integration.test_priorities import PEOPLE, _ranking, _run, _set

    completed_job(user_client, PEOPLE)
    _set(user_client, {"primary_objective": "expand_network"})
    _run(user_client)
    ranked = _ranking(user_client, "expand_network")["items"]
    top, *rest = ranked
    assert (
        user_client.put(
            f"{API}/priorities/feedback/expand_network/{top['contact_id']}", json={"label": "relevant"}
        ).status_code
        == 204
    )
    user_client.put(
        f"{API}/priorities/feedback/expand_network/{rest[0]['contact_id']}", json={"label": "not_relevant"}
    )
    # Changing your mind updates the judgment.
    user_client.put(
        f"{API}/priorities/feedback/expand_network/{rest[0]['contact_id']}", json={"label": "relevant"}
    )
    user_client.put(
        f"{API}/priorities/feedback/expand_network/{rest[0]['contact_id']}", json={"label": "not_relevant"}
    )
    shown = {i["contact_id"]: i["feedback"] for i in _ranking(user_client, "expand_network")["items"]}
    assert shown[top["contact_id"]] == "relevant" and shown[rest[0]["contact_id"]] == "not_relevant"

    ev = user_client.get(f"{API}/priorities/evaluation/expand_network").json()
    assert ev["judged"] == 2 and ev["relevant"] == 1 and ev["enough"] is False
    at10 = ev["at"][0]
    assert at10["k"] == 10 and at10["judged"] == 2 and at10["precision"] == 0.5
    assert at10["recall"] == 1.0 and at10["ndcg"] == 1.0  # the relevant one is ranked first
    assert ev["by_version"] == [{"version": 1, "judged": 2, "relevant": 1}]

    # Removing a judgment, and a person with no score for the objective.
    user_client.put(f"{API}/priorities/feedback/expand_network/{top['contact_id']}", json={"label": None})
    assert user_client.get(f"{API}/priorities/evaluation/expand_network").json()["judged"] == 1
    other = new_client()
    sign_up(other, "other-eval@example.com")
    assert (
        other.put(
            f"{API}/priorities/feedback/expand_network/{top['contact_id']}", json={"label": "relevant"}
        ).status_code
        == 404
    )


# --- AI usage and analytics -------------------------------------------------------------------------------------


class _Model:
    name = "Fake"
    model = "fake-1"

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        return Reply("Nothing to report.", input_tokens=1200, output_tokens=300)


def test_ai_usage_is_counted(user_client: TestClient, settings_override: Any) -> None:
    job = completed_job(user_client, [row("Bob", "Ray", "bob-ray", "", "Acme", "Engineer")])["id"]
    set_provider_for_tests(lambda: _Model())
    try:
        r = user_client.post(
            f"{API}/jobs/{job}/assist/chat", json={"messages": [{"role": "user", "content": "Hi"}]}
        )
        assert r.status_code == 200, r.text
    finally:
        set_provider_for_tests(None)
    assert _count(UsageEvent) == 1
    report = user_client.get(f"{API}/analytics", params={"today": TODAY}).json()["usage"]
    assert report["totals"]["calls"] == 1 and report["totals"]["input_tokens"] == 1200
    assert report["totals"]["estimated_cost"] is None and report["prices_set"] is False  # no prices: no guess
    settings_override(llm_price_input_per_mtok=1.0, llm_price_output_per_mtok=2.0)
    priced = user_client.get(f"{API}/analytics", params={"today": TODAY}).json()["usage"]["totals"]
    assert priced["estimated_cost"] == round(1200 / 1e6 * 1.0 + 300 / 1e6 * 2.0, 4)
    dash = user_client.get(f"{API}/dashboard", params={"today": TODAY}).json()["research"]
    assert dash["ai_calls_30d"] == 1 and dash["tokens_30d"] == 1500


def test_analytics_counts_records_by_week(user_client: TestClient) -> None:
    completed_job(user_client, [row("Rita", "Recruiter", "rita-r", "", "Globex", "Technical Recruiter")])
    rita = _by_name(user_client)["Rita Recruiter"]
    o = _opp(user_client, title="Backend", company_name="Globex").json()
    user_client.patch(f"{API}/opportunities/{o['id']}", params={"today": TODAY}, json={"status": "applied"})
    out = user_client.post(
        f"{API}/outreach", params={"today": TODAY}, json={"contact_id": rita["id"], "purpose": "referral"}
    ).json()
    draft = out["messages"][0]
    user_client.put(
        f"{API}/outreach/{out['id']}/messages/{draft['id']}",
        params={"today": TODAY},
        json={"body": "Hi Rita, could you refer me?"},
    )
    user_client.post(f"{API}/outreach/{out['id']}/messages/{draft['id']}/approve", params={"today": TODAY})
    sent = user_client.post(
        f"{API}/outreach/{out['id']}/messages/{draft['id']}/sent", params={"today": TODAY}, json={}
    )
    assert sent.status_code == 200, sent.text
    user_client.post(
        f"{API}/outreach/{out['id']}/replies",
        params={"today": TODAY},
        json={"body": "Sure", "response": "positive"},
    )
    a = user_client.get(f"{API}/analytics", params={"today": TODAY}).json()
    assert a["totals"]["outreach_sent"] == 1 and a["totals"]["replies"] == 1
    assert a["totals"]["applications"] == 1 and a["totals"]["opportunities"] == 1
    assert sum(w["applications"] for w in a["weeks"]) == 1
    assert next(f for f in a["funnel"] if f["status"] == "applied")["count"] == 1
    [p] = a["purposes"]
    assert p["purpose"] == "referral" and p["sent"] == 1 and p["replied"] == 1 and p["response_rate"] == 1.0
    assert a["resumes"] == [
        {"resume_id": None, "name": "No resume recorded", "applications": 1, "interviews": 0, "offers": 0}
    ]
    bad = user_client.get(f"{API}/analytics", params={"today": TODAY, "since": TODAY, "until": "2020-01-01"})
    assert bad.status_code == 422

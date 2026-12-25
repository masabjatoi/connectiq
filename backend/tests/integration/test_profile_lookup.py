"""Public-profile lookup through Bright Data, with a fake source. Real PostgreSQL, made-up people."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import get_engine, unit_of_work
from app.modules.enrichment import profiles
from app.modules.enrichment.brightdata import ProviderError, set_source_for_tests
from app.modules.enrichment.models import EnrichmentRun
from app.modules.usage.models import UsageEvent
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job, row
from tests.integration.test_contacts import _by_name

API = "/api/v1"
DAY = "2026-12-19"

ROWS = [
    row("Lena", "Lahore", "lena-l", "", "Globex", "Founder & CEO"),
    row("Dan", "Dubai", "dan-d", "", "Initech", "Co-founder"),
    row("Gone", "Away", "gone-a", "", "Initech", "Founder"),
    row("Ned", "None", "ned-n", "", "Hooli", "Founder"),
]

PROFILES: dict[str, dict[str, Any]] = {
    "lena-l": {
        "country_code": "PK",
        "city": "Lahore, Punjab, Pakistan",
        "location": "Lahore, Punjab, Pakistan",
        "name": "Lena Lahore",
        "about": "Long private text that must not be stored",
    },
    "dan-d": {"country_code": None, "location": "Dubai, United Arab Emirates"},
    "ned-n": {"country_code": None, "location": None, "city": None},
}


class Fake:
    """Answers like Bright Data: a snapshot per trigger, 'running' once, then the records."""

    name = "Bright Data"

    def __init__(self, fail: list[Exception] | None = None, url_key: str = "input_url") -> None:
        self.sent: list[list[str]] = []
        self.snapshots: dict[str, list[str]] = {}
        self.polls: dict[str, int] = {}
        self.fail = fail or []
        self.url_key = url_key

    def _maybe_fail(self) -> None:
        if self.fail:
            raise self.fail.pop(0)

    def trigger(self, urls: list[str]) -> str:
        self._maybe_fail()
        self.sent.append(urls)
        sid = f"s_{len(self.snapshots) + 1}"
        self.snapshots[sid] = urls
        return sid

    def progress(self, snapshot_id: str) -> str:
        self._maybe_fail()
        self.polls[snapshot_id] = self.polls.get(snapshot_id, 0) + 1
        return "running" if self.polls[snapshot_id] == 1 else "ready"

    def download(self, snapshot_id: str) -> list[dict[str, Any]] | None:
        out: list[dict[str, Any]] = []
        for url in self.snapshots[snapshot_id]:
            slug = url.rstrip("/").rsplit("/", 1)[-1]
            echo = {self.url_key: url} if self.url_key != "input" else {"input": {"url": url}}
            if slug in PROFILES:
                out.append({**echo, "url": url, **PROFILES[slug]})
            else:
                out.append({**echo, "error": "Page not found", "error_code": "dead_page"})
        return out


@pytest.fixture(autouse=True)
def _no_source() -> Iterator[None]:
    set_source_for_tests(lambda: None)
    yield
    set_source_for_tests(None)


def use(source: Fake | None) -> None:
    set_source_for_tests(lambda: source)


def _run_all(run_id: str) -> None:
    for _ in range(100):
        if profiles.step(uuid.UUID(run_id)) is None:
            return
    raise AssertionError("the run never finished")


def _ids(client: TestClient, *names: str) -> list[str]:
    people = _by_name(client)
    return [people[n]["id"] for n in names]


def test_lookup_records_country_and_city_with_the_profile_as_evidence(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(user_client, ROWS)
    ids = _ids(user_client, "Lena Lahore", "Dan Dubai", "Gone Away", "Ned None")
    body = {"contact_ids": ids, "limit": 10}

    assert user_client.post(f"{API}/enrichment/profile-runs", json=body).json()["error"]["code"] == (
        "profiles.not_set_up"
    )
    fake = Fake()
    use(fake)
    est = user_client.get(f"{API}/enrichment/profiles/estimate", params={"contact_id": ids[0]}).json()
    assert est == {"profiles": 1, "cost": None, "ready": True}

    started = user_client.post(f"{API}/enrichment/profile-runs", json=body)
    assert started.status_code == 201, started.text
    run = started.json()
    assert run["kind"] == "profile_lookup" and run["total"] == 4
    assert [name for name, _ in sent if name.startswith("enrichment.")] == [profiles.TASK]
    assert user_client.post(f"{API}/enrichment/profile-runs", json=body).status_code == 409

    _run_all(run["id"])
    done = user_client.get(f"{API}/enrichment/runs/{run['id']}").json()
    assert done["status"] == "completed" and done["processed"] == 4 and done["updated"] == 2
    assert done["summary"]["found"] == 2 and done["summary"]["failed"] == 1

    # Only profile URLs left the app.
    assert fake.sent == [[f"https://www.linkedin.com/in/{s}" for s in ("lena-l", "dan-d", "gone-a", "ned-n")]]

    people = _by_name(user_client)
    lena, dan = people["Lena Lahore"], people["Dan Dubai"]
    assert (lena["country"], lena["city"], lena["field_status"]["country"]) == (
        "Pakistan",
        "Lahore",
        "unverified",
    )
    assert (dan["country"], dan["city"]) == ("United Arab Emirates", "Dubai")
    assert people["Ned None"]["country"] is None and people["Gone Away"]["country"] is None

    detail = user_client.get(f"{API}/contacts/{lena['id']}").json()
    country = next(f for f in detail["fields"] if f["field"] == "country")
    assert country["source"] == "provider"
    blob = json.dumps(detail)
    assert "linkedin.com/in/lena-l" in blob and "Lahore, Punjab, Pakistan" in blob
    assert "Long private text" not in blob

    # Charged profiles are counted: three collected, the dead page is free.
    with get_engine().connect() as conn:
        n = conn.execute(select(func.count()).select_from(UsageEvent).where(UsageEvent.kind == "profile"))
        assert n.scalar() == 3

    # Everyone answered is done: looking them up again needs "redo".
    again = user_client.post(f"{API}/enrichment/profile-runs", json=body)
    assert again.json()["error"]["code"] == "profiles.nothing"
    status = user_client.get(f"{API}/enrichment/status").json()
    assert status["coverage"]["contacts_looked_up"] == 4 and status["latest_profile_run"]["id"] == run["id"]
    assert status["latest_run"] is None  # company research runs are listed apart


def test_your_country_wins_and_a_redo_replaces_only_the_old_lookup(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(user_client, ROWS)
    lena_id, dan_id = _ids(user_client, "Lena Lahore", "Dan Dubai")
    use(Fake(url_key="input"))  # the other shape Bright Data's docs show
    _run_all(
        user_client.post(f"{API}/enrichment/profile-runs", json={"contact_ids": [lena_id, dan_id]}).json()[
            "id"
        ]
    )

    mine = user_client.post(f"{API}/contacts/{dan_id}/facts", json={"field": "country", "value": "Qatar"})
    assert mine.status_code == 201, mine.text

    # Dan's country is settled by you, so only Lena is looked up again.
    PROFILES["lena-l"]["country_code"], PROFILES["lena-l"]["city"] = "DE", "Berlin, Germany"
    try:
        use(Fake())
        redo = user_client.post(
            f"{API}/enrichment/profile-runs", json={"contact_ids": [lena_id, dan_id], "redo": True}
        ).json()
        assert redo["total"] == 2  # redo includes everyone chosen
        _run_all(redo["id"])
    finally:
        PROFILES["lena-l"]["country_code"], PROFILES["lena-l"]["city"] = "PK", "Lahore, Punjab, Pakistan"
    people = _by_name(user_client)
    assert (people["Lena Lahore"]["country"], people["Lena Lahore"]["city"]) == ("Germany", "Berlin")
    assert people["Dan Dubai"]["country"] == "Qatar"
    lena = user_client.get(f"{API}/contacts/{lena_id}").json()
    country = next(f for f in lena["fields"] if f["field"] == "country")
    assert country["state"] == "unverified" and not country["conflicts"]  # the old lookup was replaced


def test_top_of_a_ranking(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    assert (
        user_client.put(
            f"{API}/priorities/day", params={"date": DAY}, json={"primary_objective": "founders"}
        ).status_code
        == 200
    )
    assert user_client.post(f"{API}/priorities/runs", json={"date": DAY}).status_code == 200
    use(Fake())
    est = user_client.get(f"{API}/enrichment/profiles/estimate", params={"objective": "founders", "limit": 2})
    assert est.json()["profiles"] == 2
    ranking = user_client.get(
        f"{API}/priorities/ranking", params={"objective": "founders", "page_size": 100}
    ).json()
    top = [i["contact_id"] for i in ranking["items"] if i["profile_url"]][:2]
    run = user_client.post(
        f"{API}/enrichment/profile-runs", json={"objective": "founders", "limit": 2}
    ).json()
    _run_all(run["id"])
    with get_engine().connect() as conn:
        looked = conn.execute(
            select(func.count())
            .select_from(profiles.Contact)
            .where(profiles.Contact.profile_looked_up_at.is_not(None))
        ).scalar()
    assert looked == 2
    people = {p["id"]: p for p in _by_name(user_client).values()}
    assert all(people[c]["id"] for c in top)
    bad = user_client.get(f"{API}/enrichment/profiles/estimate", params={"objective": "world_domination"})
    assert bad.status_code == 422
    assert user_client.get(f"{API}/enrichment/profiles/estimate").status_code == 422


def test_everyone_starts_with_the_newest_connections(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    use(Fake())
    whole = user_client.get(f"{API}/enrichment/profiles/estimate", params={"everyone": True, "limit": 100})
    people = [p for p in _by_name(user_client).values() if p["profile_url"]]
    assert whole.json()["profiles"] == len(people) > 1
    run = user_client.post(f"{API}/enrichment/profile-runs", json={"everyone": True, "limit": 1}).json()
    assert run["total"] == 1
    with get_engine().connect() as conn:
        dates = conn.execute(select(profiles.Contact.id, profiles.Contact.connected_on)).tuples().all()
    newest = max(d for _, d in dates if d is not None)
    with unit_of_work() as db:
        chosen = db.scalars(select(EnrichmentRun.item_ids)).one()
    assert dict(dates)[uuid.UUID(chosen[0])] == newest


def test_limits_wait_and_a_bad_key_stops(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    lena_id = _ids(user_client, "Lena Lahore")[0]
    slow = Fake(fail=[ProviderError("profiles.rate_limited", "Slow down.", retry_after=30)])
    use(slow)
    run = user_client.post(f"{API}/enrichment/profile-runs", json={"contact_ids": [lena_id]}).json()
    assert profiles.step(uuid.UUID(run["id"])) == 30
    _run_all(run["id"])
    done = user_client.get(f"{API}/enrichment/runs/{run['id']}").json()
    assert done["status"] == "completed" and done["summary"]["waits"] == 1 and done["updated"] == 1

    dan_id = _ids(user_client, "Dan Dubai")[0]
    use(Fake(fail=[ProviderError("profiles.bad_key", "Bright Data refused the API key.")]))
    bad = user_client.post(f"{API}/enrichment/profile-runs", json={"contact_ids": [dan_id]}).json()
    _run_all(bad["id"])
    stopped = user_client.get(f"{API}/enrichment/runs/{bad['id']}").json()
    assert stopped["status"] == "stopped" and stopped["error_code"] == "profiles.bad_key"
    assert _by_name(user_client)["Dan Dubai"]["country"] is None


def test_profile_lookup_is_private(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client, ROWS)
    use(Fake())
    lena_id = _ids(user_client, "Lena Lahore")[0]
    run = user_client.post(f"{API}/enrichment/profile-runs", json={"contact_ids": [lena_id]}).json()
    other = new_client()
    sign_up(other, "other-profiles@example.com")
    assert other.get(f"{API}/enrichment/runs/{run['id']}").status_code == 404
    assert other.post(f"{API}/enrichment/runs/{run['id']}/stop").status_code == 404
    # Someone else's contact ids pick nobody.
    nothing = other.post(f"{API}/enrichment/profile-runs", json={"contact_ids": [lena_id]})
    assert nothing.status_code == 422 and nothing.json()["error"]["code"] == "profiles.nothing"

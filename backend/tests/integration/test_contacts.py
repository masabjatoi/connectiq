"""Phase 6: canonical contacts and companies, import batches, provenance, audit, and their API."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.db.session import get_engine, unit_of_work
from app.modules.connections.models import Connection
from app.modules.contacts import facts, sync
from app.modules.contacts.facts import NewFact
from app.modules.contacts.models import Contact, ContactFact, ImportBatch
from tests.conftest import new_client, sign_up
from tests.helpers import SAMPLE_ROWS, completed_job, row

API = "/api/v1"


def _contacts(client: TestClient, **params: Any) -> list[dict[str, Any]]:
    response = client.get(f"{API}/contacts", params={"page_size": 200, **params})
    assert response.status_code == 200, response.text
    return response.json()["items"]  # type: ignore[no-any-return]


def _by_name(client: TestClient, **params: Any) -> dict[str, dict[str, Any]]:
    return {c["full_name"]: c for c in _contacts(client, **params)}


def _detail(client: TestClient, contact_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/contacts/{contact_id}")
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def _field(detail: dict[str, Any], name: str) -> dict[str, Any]:
    return next(f for f in detail["fields"] if f["field"] == name)


def _count(sql: str, **params: Any) -> int:
    with get_engine().connect() as conn:
        return int(conn.scalar(text(sql), params) or 0)


NEWER = [
    row(
        "Ada", "Lovelace", "ada-lovelace", "", "Analytical Engines", "Chief Executive Officer", "02 Dec 2026"
    ),
    row("Grace", "Hopper", "grace-hopper", "", "Navy", "Talent Acquisition Specialist", "15 Jan 2025"),
    row("Linus", "Torvalds", "linus-torvalds", "", "Linux Foundation", "Fellow", "18 Dec 2026"),
]


def test_processing_creates_one_contact_per_person_and_one_company_per_name(
    user_client: TestClient, sent: list[Any]
) -> None:
    job = completed_job(user_client)
    # SAMPLE_ROWS: 6 people with a profile URL (the duplicate URL is skipped; the same-name person is separate).
    names = sorted(c["full_name"] for c in _contacts(user_client))
    assert names == [
        "Ada Lovelace",
        "Ada Lovelace",
        "Alan Turing",
        "Edsger Dijkstra",
        "Grace Hopper",
        "Katherine Johnson",
    ]
    assert (
        _count("SELECT count(*) FROM connections WHERE job_id = :j AND contact_id IS NULL", j=job["id"]) == 0
    )
    companies = user_client.get(f"{API}/companies", params={"sort": "name"}).json()
    assert [c["name"] for c in companies["items"]] == [
        "Analytical Engines",
        "Bletchley",
        "Eindhoven",
        "Navy",
        "Other Co",
    ]
    assert all(c["contacts"] == 1 for c in companies["items"])
    batches = user_client.get(f"{API}/import-batches").json()
    assert len(batches) == 1
    assert batches[0] | {"id": None, "applied_at": None, "uploaded_at": None, "job_id": None} == {
        "id": None,
        "kind": "connections",
        "job_id": None,
        "source_filename": "Connections.csv",
        "uploaded_at": None,
        "status": "applied",
        "rows": 6,
        "contacts_new": 6,
        "contacts_existing": 0,
        "rows_unlinked": 0,
        "changes": {"position": 0, "company": 0, "email": 0},
        "applied_at": None,
        "removed_at": None,
    }


def test_a_newer_export_reuses_contacts_and_records_what_changed(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(user_client)
    before = _contacts(user_client)  # a list: SAMPLE_ROWS has two people called Ada Lovelace
    completed_job(user_client, NEWER)
    after = _contacts(user_client)
    assert len(after) == 7  # one new person; nobody duplicated
    ada = next(c for c in after if c["profile_url"].endswith("/ada-lovelace"))
    assert ada["id"] == next(c["id"] for c in before if c["profile_url"].endswith("/ada-lovelace"))
    assert ada["position"] == "Chief Executive Officer" and ada["in_latest_import"] is True
    assert ada["field_status"]["position"] == "unverified"  # imported is not verified
    assert ada["field_status"]["country"] == "unknown"
    alan = next(c for c in after if c["full_name"] == "Alan Turing")
    assert alan["in_latest_import"] is False
    assert {c["full_name"] for c in _contacts(user_client, in_latest_import=True)} == {
        "Ada Lovelace",
        "Grace Hopper",
        "Linus Torvalds",
    }
    newest = user_client.get(f"{API}/import-batches").json()[0]
    assert (newest["contacts_new"], newest["contacts_existing"]) == (1, 2)
    # Ada's newer row has a new title and no email (LinkedIn leaves out emails people no longer share).
    assert newest["changes"] == {"position": 1, "company": 0, "email": 1}

    detail = _detail(user_client, ada["id"])
    assert [i["position"] for i in detail["imports"]] == ["Chief Executive Officer", "Co-Founder & CEO"]
    assert [i["latest"] for i in detail["imports"]] == [True, False]
    assert detail["company"]["name"] == "Analytical Engines"


def test_a_blank_in_a_newer_export_never_erases_an_older_value(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(
        user_client, [row("Kim", "Lee", "kim-lee", "kim@example.com", "QA Corp", "Engineer", "01 Dec 2026")]
    )
    completed_job(user_client, [row("Kim", "Lee", "kim-lee", "", "", "Staff Engineer", "01 Dec 2026")])
    (kim,) = _contacts(user_client, q="Kim")
    assert kim["position"] == "Staff Engineer"  # a new value replaces the old one
    assert kim["company_name"] == "QA Corp" and kim["company_id"] is not None  # a blank does not
    assert kim["email"] == "kim@example.com"
    assert kim["field_status"]["company"] == "unverified"
    company = _field(_detail(user_client, kim["id"]), "company")
    assert company["value"] == "QA Corp" and company["source"] == "import"
    # The value keeps the date of the import it came from, so its age stays visible.
    position = _field(_detail(user_client, kim["id"]), "position")
    assert company["observed_at"] < position["observed_at"]

    completed_job(
        user_client, [row("Kim", "Lee", "kim-lee", "", "Beta Systems", "Staff Engineer", "01 Dec 2026")]
    )
    (kim,) = _contacts(user_client, q="Kim")
    assert kim["company_name"] == "Beta Systems"  # a newer real value still wins


def test_rows_without_a_profile_url_are_never_merged_by_name(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(
        user_client, [row("Ada", "Lovelace", None, "", "Analytical Engines", "CEO"), *SAMPLE_ROWS[:1]]
    )
    assert len(_contacts(user_client)) == 1
    batch = user_client.get(f"{API}/import-batches").json()[0]
    assert batch["rows_unlinked"] == 1
    assert _count("SELECT count(*) FROM connections WHERE contact_id IS NULL") == 1


def test_syncing_the_same_import_twice_changes_nothing(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)
    owner = uuid.UUID(user_client.get(f"{API}/auth/me").json()["id"])
    before = {c["id"]: c for c in _contacts(user_client)}
    with unit_of_work() as db:
        sync.after_import(db, owner, uuid.UUID(job["id"]))
    after = {c["id"]: c for c in _contacts(user_client)}
    assert after == before
    assert _count("SELECT count(*) FROM import_batches") == 1
    assert _count("SELECT count(*) FROM companies") == 5


def test_deleting_an_upload_keeps_people_and_import_history(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    newer = completed_job(user_client, NEWER)
    linus = _by_name(user_client)["Linus Torvalds"]

    assert user_client.delete(f"{API}/uploads/{newer['upload_id']}").status_code == 204
    people = _contacts(user_client)
    assert len(people) == 7  # nobody deleted
    ada = next(c for c in people if c["profile_url"].endswith("/ada-lovelace"))
    assert ada["position"] == "Co-Founder & CEO"  # back to the newest remaining import
    kept = _detail(user_client, linus["id"])
    assert kept["full_name"] == "Linus Torvalds" and kept["imports"] == []
    assert _field(kept, "position")["value"] is None  # no import left to say anything about the position
    batches = user_client.get(f"{API}/import-batches").json()
    assert [b["status"] for b in batches] == ["removed", "applied"]

    first = user_client.get(f"{API}/uploads").json()["items"][0]
    assert user_client.delete(f"{API}/uploads/{first['id']}").status_code == 204
    assert len(_contacts(user_client)) == 7
    assert [b["status"] for b in user_client.get(f"{API}/import-batches").json()] == ["removed", "removed"]


def test_your_value_wins_and_a_newer_disagreeing_import_is_a_conflict(
    user_client: TestClient, sent: list[Any]
) -> None:
    completed_job(user_client)
    ada = next(c for c in _contacts(user_client) if c["profile_url"].endswith("/ada-lovelace"))
    url = f"{API}/contacts/{ada['id']}/facts"

    saved = user_client.post(url, json={"field": "position", "value": "Founder", "note": "Asked her"})
    assert saved.status_code == 201, saved.text
    position = _field(saved.json(), "position")
    assert (position["value"], position["state"], position["source"]) == (
        "Founder",
        "manually_verified",
        "manual",
    )

    # A newer export says something else: shown as a conflict, your value stays.
    completed_job(user_client, NEWER)
    position = _field(_detail(user_client, ada["id"]), "position")
    assert (position["value"], position["state"]) == ("Founder", "conflicting")
    assert [c["value"] for c in position["conflicts"]] == ["Chief Executive Officer"]
    assert _contacts(user_client, field="position", state="conflicting")[0]["id"] == ada["id"]

    # Choosing the imported value ends the conflict.
    confirmed = user_client.post(url, json={"field": "position", "value": "Chief Executive Officer"}).json()
    assert _field(confirmed, "position")["state"] == "manually_verified"
    history = [c for c in _field(confirmed, "position")["candidates"] if c["source"] == "manual"]
    assert [(c["value"], c["current"]) for c in history] == [
        ("Chief Executive Officer", True),
        ("Founder", False),
    ]

    # Withdrawing your values falls back to the import.
    assert user_client.delete(f"{API}/contacts/{ada['id']}/fields/position").status_code == 204
    position = _field(_detail(user_client, ada["id"]), "position")
    assert (position["value"], position["state"], position["source"]) == (
        "Chief Executive Officer",
        "unverified",
        "import",
    )
    actions = [a["action"] for a in _detail(user_client, ada["id"])["audit"]]
    assert actions == ["fact.withdrawn", "fact.created", "fact.created"]


def test_guesses_never_outrank_imports_or_you(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    grace = _by_name(user_client)["Grace Hopper"]
    owner = uuid.UUID(user_client.get(f"{API}/auth/me").json()["id"])
    cid = uuid.UUID(grace["id"])
    with unit_of_work() as db:
        facts.add(
            db,
            owner,
            [
                NewFact(cid, "country", "Pakistan", "inferred", "inference", confidence=Decimal("0.99")),
                NewFact(cid, "position", "CEO", "inferred", "llm", confidence=Decimal("0.99")),
            ],
        )
    detail = _detail(user_client, grace["id"])
    assert (_field(detail, "country")["value"], _field(detail, "country")["state"]) == (
        "Pakistan",
        "inferred",
    )
    # The import still wins the position: confidence never raises a guess above imported data.
    assert _field(detail, "position")["value"] == "Talent Acquisition Specialist"
    assert _field(detail, "position")["state"] == "unverified"

    user_client.post(
        f"{API}/contacts/{grace['id']}/facts", json={"field": "country", "value": "United Kingdom"}
    )
    assert _field(_detail(user_client, grace["id"]), "country")["state"] == "manually_verified"
    user_client.delete(f"{API}/contacts/{grace['id']}/fields/country")
    assert _field(_detail(user_client, grace["id"]), "country")["value"] == "Pakistan"

    with pytest.raises(ValueError, match="inferred"), unit_of_work() as db:
        facts.add(db, owner, [NewFact(cid, "country", "Pakistan", "verified", "llm")])
    with pytest.raises(Exception, match="guess_is_inferred"), get_engine().begin() as conn:
        conn.execute(
            text(
                "INSERT INTO contact_facts (id, owner_id, contact_id, field, value, status, source)"
                " VALUES (:id, :o, :c, 'country', 'X', 'verified', 'llm')"
            ),
            {"id": uuid.uuid4(), "o": owner, "c": cid},
        )


def test_unknown_stays_unknown_and_can_be_stated(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    katherine = _by_name(user_client)["Katherine Johnson"]
    assert katherine["company_name"] is None and katherine["field_status"]["company"] == "unknown"
    assert katherine["id"] in {c["id"] for c in _contacts(user_client, missing="company")}
    detail = user_client.post(
        f"{API}/contacts/{katherine['id']}/facts", json={"field": "city", "note": "Not on her profile"}
    ).json()
    city = _field(detail, "city")
    assert (city["value"], city["state"], city["source"]) == (None, "unknown", "manual")
    bad = user_client.post(
        f"{API}/contacts/{katherine['id']}/facts",
        json={"field": "city", "value": "X", "source_url": "javascript:x"},
    )
    assert bad.status_code == 422
    assert (
        user_client.post(f"{API}/contacts/{katherine['id']}/facts", json={"field": "age"}).status_code == 422
    )


def test_filters_sorting_and_companies(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    assert [c["full_name"] for c in _contacts(user_client, q="bletch")] == ["Alan Turing"]
    founders = _contacts(user_client, categories="founder")
    assert [c["full_name"] for c in founders] == ["Ada Lovelace"]
    assert founders[0]["categories"] and founders[0]["seniority"] == "executive"
    assert len(_contacts(user_client, has_email=True)) == 1
    names = [c["full_name"] for c in _contacts(user_client, sort="name", order="desc")]
    assert names == sorted(names, reverse=True)
    assert user_client.get(f"{API}/contacts", params={"sort": "evil"}).status_code == 422

    navy = next(c for c in user_client.get(f"{API}/companies").json()["items"] if c["name"] == "Navy")
    assert [c["full_name"] for c in _contacts(user_client, company_id=navy["id"])] == ["Grace Hopper"]
    detail = user_client.get(f"{API}/companies/{navy['id']}").json()
    assert detail["contacts"] == 1 and detail["spellings"] == ["Navy"] and detail["hq_country"] is None


def test_company_spellings_share_one_company(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(
        user_client,
        [
            row("A", "One", "a-one", "", "Acme (Pvt) Ltd", "Engineer"),
            row("B", "Two", "b-two", "", "ACME", "Engineer"),
            row("C", "Three", "c-three", "", "Acme", "Engineer"),
        ],
    )
    companies = user_client.get(f"{API}/companies").json()["items"]
    assert len(companies) == 1 and companies[0]["contacts"] == 3


def test_other_users_records_answer_404(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    ada = _contacts(user_client)[0]
    company = user_client.get(f"{API}/companies").json()["items"][0]
    other = new_client()
    sign_up(other, "other@example.com")
    assert other.get(f"{API}/contacts/{ada['id']}").status_code == 404
    assert (
        other.post(f"{API}/contacts/{ada['id']}/facts", json={"field": "city", "value": "X"}).status_code
        == 404
    )
    assert other.delete(f"{API}/contacts/{ada['id']}/fields/city").status_code == 404
    assert other.get(f"{API}/companies/{company['id']}").status_code == 404
    assert other.get(f"{API}/contacts").json()["total"] == 0
    assert other.get(f"{API}/import-batches").json() == []
    assert new_client().get(f"{API}/contacts").status_code == 401


def test_saved_details_point_at_the_contact_and_carry_provenance(
    user_client: TestClient, sent: list[Any]
) -> None:
    job = completed_job(user_client)
    rows = user_client.get(f"{API}/jobs/{job['id']}/connections", params={"page_size": 50}).json()["items"]
    grace_row = next(r for r in rows if r["full_name"] == "Grace Hopper")
    assert grace_row["contact_id"]
    url = f"{API}/jobs/{job['id']}/connections/{grace_row['id']}/person"
    assert user_client.put(url, json={"country": "United States", "location": "Arlington"}).status_code == 200

    detail = _detail(user_client, grace_row["contact_id"])
    assert (_field(detail, "country")["value"], _field(detail, "country")["state"]) == (
        "United States",
        "manually_verified",
    )
    assert _field(detail, "city")["value"] == "Arlington"
    assert detail["saved"]["country"] == "United States"
    assert _count("SELECT count(*) FROM people WHERE contact_id = :c", c=grace_row["contact_id"]) == 1

    user_client.put(url, json={"country": None, "location": "Arlington"})
    assert _field(_detail(user_client, grace_row["contact_id"]), "country")["state"] == "unknown"
    user_client.post(url + "/events", json={"occurred_on": "2026-12-19"})
    assert _count("SELECT count(*) FROM contact_events WHERE contact_id = :c", c=grace_row["contact_id"]) == 1


def test_details_import_creates_the_contact_a_later_export_fills_in(
    user_client: TestClient, sent: list[Any]
) -> None:
    imported = user_client.post(
        f"{API}/people/import",
        files={
            "file": (
                "people.csv",
                b"Profile URL,Country,Status\nhttps://www.linkedin.com/in/new-person,Pakistan,To contact\n",
                "text/csv",
            )
        },
    )
    assert imported.status_code == 200, imported.text
    stub = _contacts(user_client)
    assert len(stub) == 1 and stub[0]["full_name"] is None
    assert (stub[0]["country"], stub[0]["field_status"]["country"]) == ("Pakistan", "unverified")

    completed_job(user_client, [row("New", "Person", "new-person", "", "Acme", "CTO")])
    people = _contacts(user_client)
    assert len(people) == 1 and people[0]["id"] == stub[0]["id"]
    assert people[0]["full_name"] == "New Person" and people[0]["country"] == "Pakistan"

    # The same file again records nothing new.
    before = _count("SELECT count(*) FROM contact_facts")
    user_client.post(
        f"{API}/people/import",
        files={
            "file": (
                "people.csv",
                b"Profile URL,Country\nhttps://www.linkedin.com/in/new-person,Pakistan\n",
                "text/csv",
            )
        },
    )
    assert _count("SELECT count(*) FROM contact_facts") == before


def test_dashboard_counts_come_from_the_database(user_client: TestClient, sent: list[Any]) -> None:
    empty = user_client.get(f"{API}/dashboard").json()
    assert empty["network"]["contacts"] == 0 and empty["latest_import"] is None

    completed_job(user_client)
    completed_job(user_client, NEWER)
    ada = next(c for c in _contacts(user_client) if c["profile_url"].endswith("/ada-lovelace"))
    user_client.post(
        f"{API}/contacts/{ada['id']}/facts", json={"field": "country", "value": "United Kingdom"}
    )
    board = user_client.get(f"{API}/dashboard").json()

    with unit_of_work() as db:
        total = db.scalar(select(func.count()).select_from(Contact))
        latest = db.scalars(select(ImportBatch).order_by(ImportBatch.uploaded_at.desc())).first()
        assert latest is not None
        in_latest = db.scalar(select(func.count()).where(Contact.last_seen_batch_id == latest.id))
        new_latest = db.scalar(select(func.count()).where(Contact.first_seen_batch_id == latest.id))
        emails = db.scalar(select(func.count()).where(Contact.email.is_not(None)))
        mine = db.scalar(
            select(func.count(func.distinct(ContactFact.contact_id))).where(ContactFact.source == "manual")
        )
        rows = db.scalar(select(func.count()).select_from(Connection))
    assert board["network"] == {
        "contacts": total,
        "in_latest_import": in_latest,
        "new_in_latest_import": new_latest,
        "not_in_latest_import": total - in_latest,
        "companies": 6,
        "with_email": emails,
        "with_country": 1,
        "with_your_details": mine,
        "with_conflicts": 0,
    }
    assert (total, in_latest, new_latest, rows) == (7, 3, 1, 9)
    assert board["field_states"]["country"]["manually_verified"] == 1
    assert board["field_states"]["country"]["unknown"] == 6
    assert board["latest_import"]["contacts_new"] == 1 and board["imports"] == 2


def test_country_is_standard_exact_and_never_text(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    people = _by_name(user_client)
    grace, alan = people["Grace Hopper"], people["Alan Turing"]

    def state(contact: dict[str, Any], field: str, value: str) -> Any:
        return user_client.post(
            f"{API}/contacts/{contact['id']}/facts", json={"field": field, "value": value}
        )

    # Any spelling or code is stored by its standard name; something that isn't a country is refused.
    assert state(grace, "country", "PK").status_code == 201
    assert _field(_detail(user_client, grace["id"]), "country")["value"] == "Pakistan"
    assert state(alan, "country", "uk").status_code == 201
    assert state(alan, "company", "Pakistan Telecom").status_code == 201
    refused = state(alan, "country", "Narnia")
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "country.unknown"
    assert _field(_detail(user_client, alan["id"]), "country")["value"] == "United Kingdom"

    # The filter matches the person's country only: Alan works at "Pakistan Telecom" but is in the UK.
    for spelling in ("Pakistan", "pakistan", "PK", "PAK", "Islamic Republic of Pakistan"):
        assert [c["full_name"] for c in _contacts(user_client, country=spelling)] == ["Grace Hopper"]
    assert [c["full_name"] for c in _contacts(user_client, q="pakistan")] == ["Alan Turing"]  # text is text
    assert user_client.get(f"{API}/contacts", params={"country": "Narnia"}).status_code == 422
    assert _contacts(user_client, country="Pakistan", categories="founder") == []
    page = user_client.get(f"{API}/contacts", params={"country": ["PK", "GB"], "page_size": 1}).json()
    assert page["total"] == 2 and len(page["items"]) == 1
    assert len(_contacts(user_client, missing="country")) == 4

    facets = user_client.get(f"{API}/contacts/facets").json()
    assert len(facets["countries"]) == 249
    counts = {c["name"]: c["count"] for c in facets["countries"] if c["count"]}
    assert counts == {"Pakistan": 1, "United Kingdom": 1}
    assert next(s for s in facets["outreach_statuses"] if s["key"] == "none")["count"] == 6
    assert len(_contacts(user_client, outreach="none")) == 6
    assert _contacts(user_client, outreach="replied") == []
    assert len(user_client.get(f"{API}/countries").json()) == 249

    # Global search: "people from Pakistan" is the country, not the text.
    today = {"today": "2026-12-20"}
    for q in ("people from Pakistan", "Show me people from Pakistan", "contacts in PK"):
        r = user_client.get(f"{API}/search", params={**today, "q": q}).json()
        assert r["interpreted_as"] == "People whose country is Pakistan"
        assert [g["type"] for g in r["groups"]] == ["contact"]
        assert [h["title"] for h in r["groups"][0]["hits"]] == ["Grace Hopper"]
    r = user_client.get(f"{API}/search", params={**today, "q": "Pakistan Telecom"}).json()
    assert r["interpreted_as"] is None
    assert [h["title"] for h in r["groups"][0]["hits"]] == ["Alan Turing"]
    r = user_client.get(f"{API}/search", params={**today, "q": "people in Narnia"}).json()
    assert r["interpreted_as"] is None  # not a country: an ordinary text search, which finds nothing
    assert all(g["total"] == 0 for g in r["groups"])


def test_cities_have_one_spelling_and_filter_exactly(user_client: TestClient, sent: list[Any]) -> None:
    completed_job(user_client)
    people = _by_name(user_client)
    grace, alan, ada = people["Grace Hopper"], people["Alan Turing"], people["Ada Lovelace"]
    owner = uuid.UUID(user_client.get(f"{API}/auth/me").json()["id"])

    def found(contact: dict[str, Any], city: str, source: str = "provider") -> NewFact:
        return NewFact(uuid.UUID(contact["id"]), "city", city, "unverified", source)

    with unit_of_work() as db:
        facts.add(
            db,
            owner,
            [
                NewFact(uuid.UUID(grace["id"]), "country", "Pakistan", "unverified", "provider"),
                found(grace, "Lahore District"),
                found(grace, "Lahore", "research"),  # another spelling of the same city: no conflict
                NewFact(uuid.UUID(alan["id"]), "country", "Pakistan", "unverified", "provider"),
                found(alan, "Islāmābād"),
                NewFact(uuid.UUID(ada["id"]), "country", "Pakistan", "unverified", "provider"),
                found(ada, "Punjab"),  # a province, not a city
            ],
        )

    detail = _detail(user_client, grace["id"])
    assert _field(detail, "city")["value"] == "Lahore"
    assert _field(detail, "city")["state"] == "unverified"  # not "conflicting"
    assert _field(_detail(user_client, alan["id"]), "city")["value"] == "Islamabad"
    assert _field(_detail(user_client, ada["id"]), "city")["value"] is None
    assert [
        c["field_status"]["city"] for c in _contacts(user_client, missing="city") if c["id"] == ada["id"]
    ] == ["unknown"]

    assert [c["full_name"] for c in _contacts(user_client, city="Lahore")] == ["Grace Hopper"]
    assert [c["full_name"] for c in _contacts(user_client, city="Lahore District")] == ["Grace Hopper"]
    assert [c["full_name"] for c in _contacts(user_client, city=["Lahore", "Islamabad"], sort="city")] == [
        "Alan Turing",
        "Grace Hopper",
    ]
    assert _contacts(user_client, city="Karachi") == []
    assert len(_contacts(user_client, country="Pakistan")) == 3

    cities = user_client.get(f"{API}/contacts/facets").json()["cities"]
    assert {(c["name"], c["country"], c["count"]) for c in cities} == {
        ("Lahore", "Pakistan", 1),
        ("Islamabad", "Pakistan", 1),
    }

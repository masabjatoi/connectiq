"""The read-only MCP connector: same answers as the app, one user's data only, never a write, never an email."""

import json
from collections.abc import Callable
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client

from app import mcp_server
from tests.conftest import new_client, sign_up
from tests.helpers import completed_job

API = "/api/v1"


@pytest.fixture
def connector(user_client: TestClient, settings_override: Callable[..., None]) -> TestClient:
    settings_override(mcp_owner_email="Owner@Example.com", mcp_timezone="Asia/Karachi")
    completed_job(user_client)
    return user_client


def _people(client: TestClient) -> dict[str, dict[str, Any]]:
    items = client.get(f"{API}/contacts", params={"page_size": 200}).json()["items"]
    return {c["full_name"]: c for c in items}


def _total(client: TestClient) -> int:
    return int(client.get(f"{API}/contacts", params={"page_size": 1}).json()["total"])


def _set(client: TestClient, person_id: str, field: str, value: str) -> None:
    r = client.post(f"{API}/contacts/{person_id}/facts", json={"field": field, "value": value})
    assert r.status_code < 300, r.text


def test_off_until_an_owner_is_configured(
    user_client: TestClient, settings_override: Callable[..., None]
) -> None:
    settings_override(mcp_owner_email=None)
    assert "MCP_OWNER_EMAIL" in mcp_server.find_people()["error"]
    settings_override(mcp_owner_email="nobody@example.com")
    assert "No ConnectIQ account" in mcp_server.network_breakdown()["error"]


def test_find_people_filters_by_where_they_live_and_never_returns_emails(connector: TestClient) -> None:
    people = _people(connector)
    _set(connector, people["Ada Lovelace"]["id"], "country", "United Arab Emirates")
    _set(connector, people["Ada Lovelace"]["id"], "city", "Dubai")
    _set(connector, people["Alan Turing"]["id"], "country", "Pakistan")

    in_uae = mcp_server.find_people(country="UAE")
    assert [p["name"] for p in in_uae["people"]] == ["Ada Lovelace"]
    assert in_uae["people"][0]["city"] == "Dubai"
    assert "email" not in json.dumps(in_uae).lower()
    assert mcp_server.find_people(city="dubai")["total"] == 1
    assert [p["name"] for p in mcp_server.find_people(text="software")["people"]] == ["Alan Turing"]
    assert mcp_server.find_people(company="bletch")["total"] == 1
    # A value that isn't a country is refused, never widened into a text search.
    assert "isn't a country" in mcp_server.find_people(country="Engineering")["error"]
    assert "Unknown seniority" in mcp_server.find_people(seniority=["boss"])["error"]
    assert mcp_server.find_people(limit=1000)["shown"] <= 50


def test_person_details_shows_how_sure_each_field_is_without_email(connector: TestClient) -> None:
    ada = _people(connector)["Ada Lovelace"]
    _set(connector, ada["id"], "country", "United Arab Emirates")
    detail = mcp_server.person_details(ada["id"])
    country = next(f for f in detail["fields"] if f["field"] == "country")
    assert country["value"] == "United Arab Emirates" and country["is"] == "manually_verified"
    assert all(f["field"] != "email" for f in detail["fields"])
    assert "ada@example.com" not in json.dumps(detail)
    assert "error" in mcp_server.person_details("not-an-id")


def test_only_the_configured_users_data_is_visible(connector: TestClient) -> None:
    other = new_client()
    sign_up(other, "someone-else@example.com")
    completed_job(other)
    theirs = _people(other)["Ada Lovelace"]["id"]
    assert mcp_server.person_details(theirs) == {"error": "No person with that id."}
    assert mcp_server.network_breakdown()["people_in_network"] == _total(connector)


def test_breakdown_counts_people_without_a_value(connector: TestClient) -> None:
    people = _people(connector)
    _set(connector, people["Ada Lovelace"]["id"], "country", "Pakistan")
    result = mcp_server.network_breakdown(by="country")
    assert result["groups"] == [{"country": "Pakistan", "people": 1}]
    assert result["without_country"] == _total(connector) - 1


def test_priorities_activity_and_posts_answer_without_errors(connector: TestClient) -> None:
    assert "goals" in mcp_server.daily_priorities(goal="nope")
    assert "No ranking yet" in mcp_server.daily_priorities(goal="founders")["error"]
    assert "emailed_or_messaged" in mcp_server.my_activity("this_week")
    assert "posts" in mcp_server.linkedin_posts("this_week")
    assert "error" in mcp_server.linkedin_posts("day", weekday="someday")


def test_tools_are_listed_as_read_only_over_the_protocol(connector: TestClient) -> None:
    async def run() -> tuple[list[Any], Any]:
        async with Client(mcp_server.server) as c:
            listed = await c.list_tools()
            called = await c.call_tool("network_breakdown", {"by": "country"})
            return listed.tools, called

    tools, called = anyio.run(run)
    assert {t.name for t in tools} == {
        "find_people",
        "person_details",
        "network_breakdown",
        "daily_priorities",
        "my_activity",
        "linkedin_posts",
    }
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert not called.is_error
    assert json.loads(called.content[0].text)["people_in_network"] == _total(connector)

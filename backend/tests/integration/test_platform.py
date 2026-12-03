import json
import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.logging import RedactQueryString, scrub_value


def test_health_and_readiness(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz")
    assert ready.status_code == 200 and ready.json()["status"] == "ready"


def test_readiness_reports_a_failed_dependency(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api import health

    def down() -> None:
        raise ConnectionError("redis down")

    monkeypatch.setattr(health, "_redis", down)
    response = client.get("/readyz")
    assert response.status_code == 503 and response.json() == {"status": "unavailable", "failed": ["redis"]}


def test_security_headers_and_request_id(client: TestClient) -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "abc-123"})
    assert response.headers["x-request-id"] == "abc-123"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    unsafe = client.get("/healthz", headers={"X-Request-ID": "<script>"})
    assert unsafe.headers["x-request-id"] != "<script>"


def test_unknown_routes_use_the_error_envelope(client: TestClient) -> None:
    body = client.get("/api/v1/nope").json()
    assert set(body["error"]) == {"code", "message", "details", "request_id"}


def test_internal_errors_never_leak(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.jobs import router as jobs_router

    def broken() -> Any:
        raise RuntimeError("traceback with Ada Lovelace")

    monkeypatch.setattr(jobs_router, "CATEGORIES", property(broken))  # iterating a property object raises
    response = TestClient(client.app, raise_server_exceptions=False).get("/api/v1/meta/categories")
    assert response.status_code == 500
    assert response.json()["error"]["message"] == "Something went wrong on our side."
    assert "Ada" not in response.text


def test_log_scrubber_removes_personal_data() -> None:
    event = {"email": "ada@example.com", "note": "contact ada@example.com", "count": 3, "first_name": "Ada"}
    scrubbed = scrub_value("event", event)
    assert "ada@example.com" not in json.dumps(scrubbed)
    assert scrubbed["count"] == 3 and scrubbed["first_name"] == "[redacted]"


def test_access_log_query_strings_are_redacted() -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        "%s",
        ("1.2.3.4", "GET", "/api/v1/jobs/x/connections?q=Ada", "1.1", 200),
        None,
    )
    RedactQueryString().filter(record)
    assert isinstance(record.args, tuple) and "Ada" not in record.args[2]

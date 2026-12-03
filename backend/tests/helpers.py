"""Synthetic CSV builders. Tests never use real people's data."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.modules.jobs import pipeline

HEADER = ["First Name", "Last Name", "URL", "Email Address", "Company", "Position", "Connected On"]
PREAMBLE = (
    "Notes:\n"
    '"When exporting your connection data, you may notice that some of the email addresses are missing."\n'
    "\n"
)


def _cell(value: str) -> str:
    if any(ch in value for ch in ',"\n'):
        return '"' + value.replace('"', '""') + '"'
    return value


def row(
    first: str = "Ada",
    last: str = "Lovelace",
    slug: str | None = "ada-lovelace",
    email: str = "",
    company: str = "Analytical Engines",
    position: str = "Founder",
    connected: str = "02 Dec 2026",
) -> list[str]:
    url = f"https://www.linkedin.com/in/{slug}" if slug else ""
    return [first, last, url, email, company, position, connected]


def make_csv(
    rows: list[list[str]], *, preamble: bool = True, header: list[str] | None = None, delimiter: str = ","
) -> bytes:
    lines = [delimiter.join(_cell(c) for c in (header or HEADER))]
    lines += [delimiter.join(_cell(c) for c in r) for r in rows]
    return ((PREAMBLE if preamble else "") + "\n".join(lines) + "\n").encode("utf-8")


SAMPLE_ROWS = [
    row(
        "Ada",
        "Lovelace",
        "ada-lovelace",
        "ada@example.com",
        "Analytical Engines",
        "Co-Founder & CEO",
        "02 Dec 2026",
    ),
    row("Grace", "Hopper", "grace-hopper", "", "Navy", "Talent Acquisition Specialist", "15 Jan 2025"),
    row("Alan", "Turing", "alan-turing", "", "Bletchley", "Senior Software Engineer", "01 Mar 2024"),
    row("Katherine", "Johnson", "katherine-johnson", "", "", "Account Executive", "20 Jun 2026"),
    row("Edsger", "Dijkstra", "edsger-dijkstra", "", "Eindhoven", "", "11 Nov 2023"),
    row("", "", None, "", "", "", "05 May 2025"),  # no identity: skipped
    row("Ada", "Lovelace", "ADA-LOVELACE/", "", "Elsewhere", "Founder", "03 Dec 2026"),  # duplicate URL
    row(
        "Ada", "Lovelace", "ada-lovelace-2", "", "Other Co", "HR Manager", "04 Dec 2026"
    ),  # same name, new person
]


def upload(client: TestClient, data: bytes, name: str = "Connections.csv") -> Any:
    return client.post("/api/v1/uploads", files={"file": (name, data, "text/csv")})


def process(client: TestClient, upload_id: str, filters: dict[str, Any] | None = None) -> Any:
    return client.post(f"/api/v1/uploads/{upload_id}/process", json={"filters": filters or {}})


def completed_job(client: TestClient, rows: list[list[str]] | None = None) -> dict[str, Any]:
    """Upload, process (running the pipeline directly, as the worker would) and return the finished job."""
    up = upload(client, make_csv(rows or SAMPLE_ROWS))
    assert up.status_code in (200, 201), up.text
    job = process(client, up.json()["id"]).json()
    pipeline.run(uuid.UUID(job["id"]))
    result = client.get(f"/api/v1/jobs/{job['id']}").json()
    assert result["status"] == "completed", result
    return result  # type: ignore[no-any-return]

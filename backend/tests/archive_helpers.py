"""Synthetic LinkedIn archives for the Phase 7 tests. Made-up people only; never real archive data."""

import io
import zipfile
from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import _cell, make_csv

OWNER = ("Sam Owner", "https://www.linkedin.com/in/sam-owner")
GRACE = ("Grace Hopper", "https://www.linkedin.com/in/grace-hopper")
ALAN = ("Alan Turing", "https://www.linkedin.com/in/alan-turing")
STRANGER = ("Stranger Danger", "https://www.linkedin.com/in/stranger-x")

MSG_HEADER = [
    "CONVERSATION ID",
    "CONVERSATION TITLE",
    "FROM",
    "SENDER PROFILE URL",
    "TO",
    "RECIPIENT PROFILE URLS",
    "DATE",
    "SUBJECT",
    "CONTENT",
    "FOLDER",
    "ATTACHMENTS",
]
INV_HEADER = ["From", "To", "Sent At", "Message", "Direction", "inviterProfileUrl", "inviteeProfileUrl"]


def msg(
    cid: str,
    sender: tuple[str, str],
    to: tuple[str, str],
    when: str,
    content: str,
    *,
    title: str = "",
    folder: str = "INBOX",
) -> list[str]:
    return [cid, title, sender[0], sender[1], to[0], to[1], when, "", content, folder, ""]


# Five conversations: two with connections (one replied), one with a non-connection, one where the other person has
# no profile URL but the same name as a contact, and one from a sender nobody knows.
MESSAGES = [
    msg("c1", OWNER, GRACE, "2026-10-01 09:00:00 UTC", "Hello Grace"),
    msg("c1", GRACE, OWNER, "2026-10-02 10:00:00 UTC", "Hi Sam, happy to help"),
    msg("c1", OWNER, GRACE, "2026-10-03 11:00:00 UTC", "Thanks!"),
    msg("c2", OWNER, ALAN, "2026-09-01 08:00:00 UTC", "Hello Alan"),
    msg("c3", STRANGER, OWNER, "2026-08-01 08:00:00 UTC", "Saw your profile"),
    msg("c3", OWNER, STRANGER, "2026-08-02 08:00:00 UTC", "Thanks for reaching out"),
    msg(
        "c4",
        ("Katherine Johnson", ""),
        OWNER,
        "2026-07-01 08:00:00 UTC",
        "Old note",
        title="Hi",
        folder="ARCHIVE",
    ),
]
EXTRA = msg("c2", ALAN, OWNER, "2026-11-01 08:00:00 UTC", "Sorry for the late reply")

INVITATIONS = [
    [OWNER[0], GRACE[0], "9/1/26, 10:00 AM", "", "OUTGOING", OWNER[1], GRACE[1]],
    [OWNER[0], STRANGER[0], "9/2/26, 11:30 AM", "Let's connect", "OUTGOING", OWNER[1], STRANGER[1]],
    [
        "Ada Lovelace",
        OWNER[0],
        "8/15/26, 3:05 PM",
        "",
        "INCOMING",
        "https://www.linkedin.com/in/ada-lovelace",
        OWNER[1],
    ],
]


def table(header: list[str], rows: list[list[str]]) -> bytes:
    lines = [",".join(_cell(c) for c in header)] + [",".join(_cell(c) for c in r) for r in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


class _FixedTimes:
    """Writes zip entries with a fixed timestamp, so the same content always gives the same bytes.

    zipfile stamps each entry with the current time (2-second resolution); two builds of one archive could
    then differ, and the app, which spots a repeated upload by its hash, would rightly see a new file."""

    def __init__(self, zf: zipfile.ZipFile) -> None:
        self._zf = zf

    def writestr(self, name: str, data: str | bytes) -> None:
        info = zipfile.ZipInfo(name, date_time=(2026, 12, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        self._zf.writestr(info, data)


def archive(
    messages: list[list[str]] | None = None,
    invitations: list[list[str]] | None = None,
    connections: list[list[str]] | None = None,
    *,
    extra: dict[str, bytes] | None = None,
    folder: str = "Complete_LinkedInDataExport_12-01-2026",
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        z = _FixedTimes(zf)
        z.writestr(f"{folder}/messages.csv", table(MSG_HEADER, MESSAGES if messages is None else messages))
        z.writestr(
            f"{folder}/Invitations.csv",
            table(INV_HEADER, INVITATIONS if invitations is None else invitations),
        )
        if connections is not None:
            z.writestr(f"{folder}/Connections.csv", make_csv(connections))
        z.writestr(f"{folder}/Profile.csv", b"First Name,Last Name\nSam,Owner\n")
        if "Saved_Items.csv" not in (extra or {}):
            z.writestr(f"{folder}/Saved_Items.csv", b"savedItem,Saved At\na,b\nc,d\n")
        for name, content in (extra or {}).items():
            z.writestr(f"{folder}/{name}", content)
    return buf.getvalue()


def upload_archive(client: TestClient, data: bytes, name: str = "linkedin.zip") -> Any:
    return client.post("/api/v1/archive-imports", files={"file": (name, data, "application/zip")})


def apply(client: TestClient, import_id: str, **body: Any) -> Any:
    return client.post(f"/api/v1/archive-imports/{import_id}/apply", json=body or {})


def imported(client: TestClient, data: bytes | None = None, **body: Any) -> dict[str, Any]:
    up = upload_archive(client, data or archive())
    assert up.status_code in (200, 201), up.text
    res = apply(client, up.json()["id"], **body)
    assert res.status_code == 200, res.text
    return res.json()  # type: ignore[no-any-return]

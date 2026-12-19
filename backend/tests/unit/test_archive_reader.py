"""Phase 7: reading a LinkedIn archive safely, and parsing its files. Synthetic data only."""

import io
import zipfile
from datetime import UTC, datetime

import pytest

from app.modules.archive import plan, reader
from tests.archive_helpers import INVITATIONS, MESSAGES, MSG_HEADER, OWNER, archive, table


def test_finds_files_under_a_top_folder() -> None:
    a = reader.open_archive(archive())
    assert set(a.files) == {"messages.csv", "Invitations.csv", "Saved_Items.csv"}
    assert "Profile.csv" in a.members and "Profile.csv" not in a.files


def test_refuses_too_large_members(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reader, "MAX_MEMBER_BYTES", 100)
    with pytest.raises(reader.ArchiveProblem) as exc:
        reader.open_archive(archive(extra={"Connections.csv": b"x" * 10_000}))
    assert exc.value.code == "archive.too_large"


def test_refuses_too_many_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reader, "MAX_MEMBERS", 3)
    with pytest.raises(reader.ArchiveProblem) as exc:
        reader.open_archive(archive())
    assert exc.value.code == "archive.too_many_files"


def test_refuses_unexpected_columns() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("messages.csv", b"a,b\n1,2\n")
    a = reader.open_archive(buf.getvalue())
    with pytest.raises(reader.ArchiveProblem) as exc:
        reader.parse_messages(a.files["messages.csv"])
    assert exc.value.code == "archive.unexpected_columns"


def test_dates() -> None:
    assert reader.parse_when("2026-11-30 12:34:56 UTC") == datetime(2026, 11, 30, 12, 34, 56, tzinfo=UTC)
    assert reader.parse_when("9/2/26, 11:30 AM") == datetime(2026, 9, 2, 11, 30, tzinfo=UTC)
    assert reader.parse_when("9/2/26, 1:05 PM") == datetime(2026, 9, 2, 13, 5, tzinfo=UTC)
    assert reader.parse_when("") is None and reader.parse_when("next tuesday") is None


def test_messages_owner_and_direction() -> None:
    msgs = reader.parse_messages(table(MSG_HEADER, MESSAGES))
    invs = reader.parse_invitations(reader.open_archive(archive()).files["Invitations.csv"])
    assert len(msgs) == 7 and len(invs) == len(INVITATIONS)
    owner = reader.detect_owner(msgs, invs)
    assert owner == "in/sam-owner"
    own = plan.owner_names(msgs, owner)
    assert own == {"sam owner"}
    assert [plan.direction(m, owner, own) for m in msgs] == [
        "outbound",
        "inbound",
        "outbound",
        "outbound",
        "inbound",
        "outbound",
        "inbound",
    ]
    convs = {c.external_id: c for c in plan.conversations(msgs, owner)}
    assert [(p.key, p.name) for p in convs["c1"].participants] == [("in/grace-hopper", "Grace Hopper")]
    assert [(p.key, p.name) for p in convs["c4"].participants] == [(None, "Katherine Johnson")]
    assert convs["c1"].first_at and convs["c1"].last_at and convs["c1"].first_at < convs["c1"].last_at
    # Every message has its own fingerprint, and the same row always gives the same one.
    assert len({m.source_ref for m in msgs}) == 7
    assert [m.source_ref for m in reader.parse_messages(table(MSG_HEADER, MESSAGES))] == [
        m.source_ref for m in msgs
    ]


def test_owner_from_invitations_when_there_are_no_messages() -> None:
    invs = reader.parse_invitations(reader.open_archive(archive()).files["Invitations.csv"])
    assert reader.detect_owner([], invs) == "in/sam-owner"
    assert reader.detect_owner([], []) is None


def test_conversation_with_only_the_owner_gets_a_placeholder() -> None:
    from tests.archive_helpers import msg

    msgs = reader.parse_messages(
        table(MSG_HEADER, [msg("solo", OWNER, ("", ""), "2026-01-01 00:00:00 UTC", "note to self")])
    )
    convs = plan.conversations(msgs, "in/sam-owner")
    assert [(p.key, p.name, p.placeholder) for p in convs[0].participants] == [(None, None, True)]


def test_invitation_counterpart() -> None:
    invs = reader.parse_invitations(reader.open_archive(archive()).files["Invitations.csv"])
    assert [plan.counterpart(i, "in/sam-owner").key for i in invs] == [
        "in/grace-hopper",
        "in/stranger-x",
        "in/ada-lovelace",
    ]

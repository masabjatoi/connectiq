"""Read a LinkedIn data archive (ZIP) safely and parse the files Phase 7 uses. No database access.

Safety: the ZIP is read in memory and never extracted to disk; member names are only compared, never used as paths.
Encrypted members are refused, and every member is read with a size cap, whatever its header claims, so a ZIP bomb
stops at the cap. Only the files listed in KNOWN are read at all.
"""

import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.core.errors import UnprocessableError
from app.modules.connections.normalize import clean_text, normalize_profile_url

# Files read now, and files recognized for later phases (counted only).
CONNECTIONS = "Connections.csv"
MESSAGES = "messages.csv"
INVITATIONS = "Invitations.csv"
JOB_APPLICATIONS = "Jobs/Job Applications.csv"
SAVED_JOBS = "Jobs/Saved Jobs.csv"
SAVED_ITEMS = "Saved_Items.csv"
CAREER = (JOB_APPLICATIONS, SAVED_JOBS, SAVED_ITEMS)
LATER = {
    "Company Follows.csv": "company follows (not imported yet)",
}
KNOWN = (CONNECTIONS, MESSAGES, INVITATIONS, *CAREER, *LATER)

MAX_MEMBER_BYTES = 50 * 1024 * 1024
MAX_TOTAL_BYTES = 120 * 1024 * 1024
MAX_MEMBERS = 2000


class ArchiveProblem(UnprocessableError):
    pass


@dataclass(frozen=True)
class Archive:
    sha256: str
    members: list[str]  # every name in the ZIP, for the preview
    files: dict[str, bytes]  # the KNOWN members present, by name


def _base(name: str) -> str:
    """A member's name below an optional top folder ("Complete_LinkedInDataExport/messages.csv" -> "messages.csv")."""
    parts = [p for p in name.replace("\\", "/").split("/") if p]
    for known in KNOWN:
        k = known.split("/")
        if [p.lower() for p in parts[-len(k) :]] == [p.lower() for p in k]:
            return known
    return "/".join(parts)


def _read_capped(z: zipfile.ZipFile, info: zipfile.ZipInfo, cap: int) -> bytes:
    out = bytearray()
    with z.open(info) as f:
        while chunk := f.read(64 * 1024):
            out += chunk
            if len(out) > cap:
                raise ArchiveProblem("archive.too_large", f"{_base(info.filename)} is larger than the limit.")
    return bytes(out)


def open_archive(data: bytes) -> Archive:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
    except (zipfile.BadZipFile, ValueError) as exc:
        raise ArchiveProblem(
            "archive.not_zip", "That isn't a ZIP file. Upload the archive LinkedIn sent you, as it came."
        ) from exc
    if len(infos) > MAX_MEMBERS:
        raise ArchiveProblem(
            "archive.too_many_files", "That ZIP has too many files to be a LinkedIn archive."
        )
    files: dict[str, bytes] = {}
    total = 0
    for info in infos:
        if info.is_dir():
            continue
        name = _base(info.filename)
        if name not in KNOWN or name in files:
            continue
        if info.flag_bits & 0x1:
            raise ArchiveProblem("archive.encrypted", "That archive is password-protected.")
        try:
            content = _read_capped(z, info, MAX_MEMBER_BYTES)
        except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError) as exc:
            raise ArchiveProblem("archive.unreadable", f"{name} in the archive can't be read.") from exc
        total += len(content)
        if total > MAX_TOTAL_BYTES:
            raise ArchiveProblem("archive.too_large", "The files in that archive are larger than the limit.")
        files[name] = content
    if MESSAGES not in files and INVITATIONS not in files and CONNECTIONS not in files:
        raise ArchiveProblem(
            "archive.not_linkedin",
            "That ZIP has no Connections.csv, messages.csv or Invitations.csv: it doesn't look like a LinkedIn archive.",
        )
    names = [i.filename.replace("\\", "/").strip("/") for i in infos if not i.is_dir()]
    tops = {n.split("/", 1)[0] for n in names}
    if len(tops) == 1 and all("/" in n for n in names):  # one folder holding everything: list names inside it
        names = [n.split("/", 1)[1] for n in names]
    members = sorted(_base(n) for n in names)
    return Archive(sha256=hashlib.sha256(data).hexdigest(), members=members, files=files)


def _rows(data: bytes, required: tuple[str, ...]) -> list[dict[str, str]]:
    """CSV rows as dicts. LinkedIn sometimes puts notes above the header: the header is the first line that has every
    required column."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    reader = csv.reader(io.StringIO(text))
    header: list[str] | None = None
    out: list[dict[str, str]] = []
    for n, row in enumerate(reader):
        if header is None:
            stripped = [c.strip() for c in row]
            if all(r in stripped for r in required):
                header = stripped
            elif n > 20:
                break
            continue
        if not any(c.strip() for c in row):
            continue
        out.append({h: (row[i] if i < len(row) else "") for i, h in enumerate(header)})
    if header is None:
        raise ArchiveProblem(
            "archive.unexpected_columns",
            f"A file in the archive doesn't have the columns {', '.join(required)}.",
        )
    return out


def count_rows(data: bytes) -> int:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    return max(len(rows) - 1, 0)


_DATE_FORMATS = ("%Y-%m-%d %H:%M:%S", "%m/%d/%y, %I:%M %p", "%m/%d/%Y, %I:%M %p", "%Y-%m-%dT%H:%M:%S")


def parse_when(value: str | None) -> datetime | None:
    """LinkedIn writes message dates as "2026-11-30 12:34:56 UTC" and invitation dates as "11/30/26, 12:34 PM"."""
    raw = clean_text(value)
    if not raw:
        return None
    raw = raw.removesuffix(" UTC").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _key(url: str | None) -> str | None:
    p = normalize_profile_url(url)
    return p.key if p else None


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",")]


def fingerprint(*parts: str | None) -> str:
    return hashlib.sha256("\x1f".join(p or "" for p in parts).encode()).hexdigest()


@dataclass(frozen=True)
class Person:
    key: str | None
    name: str | None


@dataclass
class MessageRow:
    conversation_id: str
    title: str | None
    sender: Person
    recipients: list[Person]
    sent_at: datetime | None
    subject: str | None
    body: str | None
    folder: str | None
    has_attachments: bool
    source_ref: str = ""


def parse_messages(data: bytes) -> list[MessageRow]:
    out: list[MessageRow] = []
    for r in _rows(data, ("CONVERSATION ID", "FROM", "DATE")):
        cid = clean_text(r.get("CONVERSATION ID"))
        if not cid:
            continue
        names = _split(r.get("TO"))
        urls = _split(r.get("RECIPIENT PROFILE URLS"))
        recipients: list[Person] = []
        for i in range(max(len(names), len(urls))):
            name = clean_text(names[i]) if i < len(names) else None
            key = _key(urls[i]) if i < len(urls) else None
            if name or key:
                recipients.append(Person(key, name))
        sender_url = r.get("SENDER PROFILE URL")
        body = r.get("CONTENT") or None
        m = MessageRow(
            conversation_id=cid,
            title=clean_text(r.get("CONVERSATION TITLE")),
            sender=Person(_key(sender_url), clean_text(r.get("FROM"))),
            recipients=recipients,
            sent_at=parse_when(r.get("DATE")),
            subject=clean_text(r.get("SUBJECT")),
            body=body,
            folder=clean_text(r.get("FOLDER")),
            has_attachments=bool(clean_text(r.get("ATTACHMENTS"))),
        )
        m.source_ref = fingerprint("message", cid, r.get("DATE"), (sender_url or "").strip(), body)
        out.append(m)
    return out


@dataclass
class InvitationRow:
    direction: str  # outgoing | incoming
    inviter: Person
    invitee: Person
    sent_at: datetime | None
    message: str | None
    source_ref: str = ""


def parse_invitations(data: bytes) -> list[InvitationRow]:
    out: list[InvitationRow] = []
    for r in _rows(data, ("From", "To", "Direction")):
        direction = (clean_text(r.get("Direction")) or "").lower()
        if direction not in ("outgoing", "incoming"):
            continue
        inv = InvitationRow(
            direction=direction,
            inviter=Person(_key(r.get("inviterProfileUrl")), clean_text(r.get("From"))),
            invitee=Person(_key(r.get("inviteeProfileUrl")), clean_text(r.get("To"))),
            sent_at=parse_when(r.get("Sent At")),
            message=clean_text(r.get("Message")),
        )
        inv.source_ref = fingerprint(
            "invitation",
            direction,
            r.get("Sent At"),
            inv.inviter.key or inv.inviter.name,
            inv.invitee.key or inv.invitee.name,
        )
        out.append(inv)
    return out


@dataclass(frozen=True)
class JobRow:
    """A job you applied to or saved on LinkedIn. Your own email and phone, and your screening answers, are in the
    file but never read."""

    title: str
    company: str | None
    url: str | None
    when: datetime | None
    resume: str | None = None


def _jobs(data: bytes, date_col: str, with_resume: bool) -> list[JobRow]:
    out: list[JobRow] = []
    for r in _rows(data, ("Job Url", "Job Title")):
        title = clean_text(r.get("Job Title"))
        url = clean_text(r.get("Job Url"))
        if not title and not url:
            continue
        out.append(
            JobRow(
                title=(title or "Job")[:300],
                company=clean_text(r.get("Company Name")),
                url=url if url and url.lower().startswith(("https://", "http://")) else None,
                when=parse_when(r.get(date_col)),
                resume=clean_text(r.get("Resume Name")) if with_resume else None,
            )
        )
    return out


def parse_job_applications(data: bytes) -> list[JobRow]:
    return _jobs(data, "Application Date", True)


def parse_saved_jobs(data: bytes) -> list[JobRow]:
    return _jobs(data, "Saved Date", False)


@dataclass(frozen=True)
class SavedRow:
    url: str
    when: datetime | None


def parse_saved_items(data: bytes) -> list[SavedRow]:
    out: list[SavedRow] = []
    for r in _rows(data, ("savedItem",)):
        url = clean_text(r.get("savedItem"))
        if url and url.lower().startswith(("https://", "http://")):
            out.append(SavedRow(url, parse_when(r.get("CreatedTime") or r.get("Saved At"))))
    return out


def detect_owner(messages: list[MessageRow], invitations: list[InvitationRow]) -> str | None:
    """The archive owner's profile key: the one person in (nearly) every conversation, else the inviter of outgoing
    invitations. None when the archive doesn't say clearly; nothing is guessed."""
    conversations: dict[str, set[str]] = {}
    for m in messages:
        keys = conversations.setdefault(m.conversation_id, set())
        keys.update(p.key for p in (m.sender, *m.recipients) if p.key)
    if conversations:
        counts: dict[str, int] = {}
        for keys in conversations.values():
            for k in keys:
                counts[k] = counts.get(k, 0) + 1
        best = max(counts.items(), key=lambda kv: kv[1], default=None)
        with_urls = sum(1 for keys in conversations.values() if keys)
        if best and with_urls and best[1] >= 0.9 * with_urls:
            return best[0]
    inviters = {i.inviter.key for i in invitations if i.direction == "outgoing" and i.inviter.key}
    invitees = {i.invitee.key for i in invitations if i.direction == "incoming" and i.invitee.key}
    candidates = inviters | invitees
    if len(candidates) == 1:
        return next(iter(candidates))
    return None


@dataclass
class ConnectionSummary:
    rows: int = 0
    keys: dict[str, dict[str, str | None]] = field(default_factory=dict)  # key -> position, company, email
    without_url: int = 0
    duplicates: int = 0
    no_email: int = 0
    no_company: int = 0
    no_position: int = 0


def summarize_connections(data: bytes) -> ConnectionSummary:
    from app.modules.connections.normalize import normalize_email

    s = ConnectionSummary()
    for r in _rows(data, ("First Name", "Last Name", "URL")):
        s.rows += 1
        key = _key(r.get("URL"))
        if not key:
            s.without_url += 1
            continue
        if key in s.keys:
            s.duplicates += 1
            continue
        email = normalize_email(r.get("Email Address"))
        company = clean_text(r.get("Company"))
        position = clean_text(r.get("Position"))
        s.no_email += email is None
        s.no_company += company is None
        s.no_position += position is None
        s.keys[key] = {"position": position, "company": company, "email": email}
    return s


_WS = re.compile(r"\s+")


def name_key(name: str | None) -> str | None:
    """For suggesting candidates only (never for linking): case- and space-insensitive full name."""
    n = clean_text(name)
    return _WS.sub(" ", n).lower() if n else None

"""Your conversations in one place: LinkedIn chats from your imported archive, joined with the messages you sent or
logged through outreach, one thread per person. Read only.

A group chat, or a chat with someone who isn't matched to a contact, is a thread of its own.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.modules.archive.models import Conversation, ConversationParticipant, Message
from app.modules.connections.filters import escape_like
from app.modules.contacts.models import Contact
from app.modules.outreach.models import Outreach, OutreachMessage

Show = Literal["all", "theirs", "yours", "never_answered"]
_EPOCH = datetime.min.replace(tzinfo=UTC)
MAX_MESSAGES = 1000


@dataclass
class Thread:
    key: uuid.UUID  # the contact, or the conversation when there's no single contact
    name: str
    contact: Contact | None = None
    group: bool = False
    conversations: list[uuid.UUID] = field(default_factory=list)
    last_at: datetime | None = None
    last_direction: str = "outbound"
    snippet: str = ""
    sent: int = 0
    received: int = 0

    def add(self, direction: str, n: int) -> None:
        if direction == "inbound":
            self.received += n
        else:
            self.sent += n

    def latest(self, at: datetime | None, direction: str, body: str | None) -> None:
        if self.last_at is None or (at or _EPOCH) >= self.last_at:
            self.last_at, self.last_direction = at, direction
            self.snippet = " ".join((body or "").split())[:160]


def threads(db: Session, owner_id: uuid.UUID) -> dict[uuid.UUID, Thread]:
    """Every thread, unsorted. One person's chats and outreach messages are one thread."""
    people: dict[uuid.UUID, list[tuple[str | None, uuid.UUID | None]]] = {}
    for conv_id, name, contact_id in db.execute(
        select(
            ConversationParticipant.conversation_id,
            ConversationParticipant.name,
            ConversationParticipant.contact_id,
        ).where(ConversationParticipant.owner_id == owner_id)
    ):
        people.setdefault(conv_id, []).append((name, contact_id))
    outreach_contacts = select(Outreach.contact_id).where(Outreach.owner_id == owner_id)
    known = {c for group in people.values() for _, c in group if c}
    contacts = {
        c.id: c
        for c in db.scalars(
            select(Contact).where(
                Contact.owner_id == owner_id, or_(Contact.id.in_(known), Contact.id.in_(outreach_contacts))
            )
        )
    }

    out: dict[uuid.UUID, Thread] = {}
    of_conversation: dict[uuid.UUID, Thread] = {}
    for conv_id, title in db.execute(
        select(Conversation.id, Conversation.title).where(Conversation.owner_id == owner_id)
    ):
        group = people.get(conv_id, [])
        contact = contacts.get(group[0][1]) if len(group) == 1 and group[0][1] else None
        key = contact.id if contact else conv_id
        if key not in out:
            names = [n for n, _ in group if n]
            out[key] = Thread(
                key=key,
                name=(contact.full_name if contact else None)
                or (names[0] if len(group) == 1 and names else title)
                or ", ".join(names)
                or "Unknown person",
                contact=contact,
                group=len(group) > 1,
            )
        out[key].conversations.append(conv_id)
        of_conversation[conv_id] = out[key]

    mine = Message.owner_id == owner_id
    for conv_id, direction, n in db.execute(
        select(Message.conversation_id, Message.direction, func.count())
        .where(mine)
        .group_by(Message.conversation_id, Message.direction)
    ):
        of_conversation[conv_id].add(direction, n)
    for conv_id, at, direction, body in db.execute(
        select(Message.conversation_id, Message.sent_at, Message.direction, Message.body)
        .distinct(Message.conversation_id)
        .where(mine)
        .order_by(Message.conversation_id, Message.sent_at.desc().nulls_last(), Message.id.desc())
    ):
        of_conversation[conv_id].latest(at, direction, body)

    for contact_id, m in db.execute(
        select(Outreach.contact_id, OutreachMessage)
        .join(OutreachMessage, OutreachMessage.outreach_id == Outreach.id)
        .where(Outreach.owner_id == owner_id, OutreachMessage.state.in_(("sent", "received")))
        .order_by(OutreachMessage.occurred_at)
    ):
        c = contacts[contact_id]
        t = out.setdefault(contact_id, Thread(key=contact_id, name=c.full_name or "(no name)", contact=c))
        t.add(m.direction, 1)
        t.latest(m.occurred_at, m.direction, m.body)
    return out


def _shown(t: Thread, show: Show) -> bool:
    if show == "theirs":
        return t.last_direction == "inbound"
    if show == "yours":
        return t.last_direction == "outbound"
    return show == "all" or not t.received


def listing(
    db: Session, owner_id: uuid.UUID, show: Show, q: str | None, offset: int, limit: int
) -> tuple[list[Thread], int, dict[str, int]]:
    rows = list(threads(db, owner_id).values())
    if q and (words := q.strip().lower()):
        like = f"%{escape_like(words)}%"
        saying = set(
            db.scalars(
                select(Message.conversation_id).where(
                    Message.owner_id == owner_id, func.lower(Message.body).like(like, escape="\\")
                )
            )
        ) | set(
            db.scalars(
                select(Outreach.contact_id)
                .join(OutreachMessage, OutreachMessage.outreach_id == Outreach.id)
                .where(
                    Outreach.owner_id == owner_id,
                    OutreachMessage.state.in_(("sent", "received")),
                    func.lower(OutreachMessage.body).like(like, escape="\\"),
                )
            )
        )
        rows = [
            t
            for t in rows
            if words in t.name.lower()
            or (t.contact and words in (t.contact.company_name or "").lower())
            or t.key in saying
            or saying.intersection(t.conversations)
        ]
    shows: tuple[Show, ...] = ("all", "theirs", "yours", "never_answered")
    counts: dict[str, int] = {s: sum(_shown(t, s) for t in rows) for s in shows}
    rows = sorted((t for t in rows if _shown(t, show)), key=lambda t: t.last_at or _EPOCH, reverse=True)
    return rows[offset : offset + limit], len(rows), counts


@dataclass
class Line:
    id: uuid.UUID
    direction: str
    sender: str | None
    at: datetime | None
    subject: str | None
    body: str | None
    has_attachments: bool
    source: Literal["linkedin", "outreach"]
    channel: str


@dataclass
class Opened:
    thread: Thread
    linkedin_url: str | None
    outreach_id: uuid.UUID | None  # the latest outreach with them
    lines: list[Line]


def _same(body: str | None) -> str:
    return " ".join((body or "").split())[:200].lower()


def open_thread(db: Session, owner_id: uuid.UUID, key: uuid.UUID) -> Opened:
    """One thread's messages, oldest first. A message that is both logged and in the archive is shown once."""
    t = threads(db, owner_id).get(key)
    if t is None:
        raise not_found()
    archived = db.scalars(
        select(Message)
        .where(Message.owner_id == owner_id, Message.conversation_id.in_(t.conversations))
        .order_by(Message.sent_at.desc().nulls_last(), Message.id.desc())
        .limit(MAX_MESSAGES)
    ).all()
    lines = [
        Line(
            m.id,
            m.direction,
            m.sender_name,
            m.sent_at,
            m.subject,
            m.body,
            m.has_attachments,
            "linkedin",
            "linkedin",
        )
        for m in archived
    ]
    seen = {(line.direction, _same(line.body)) for line in lines}
    outreach_id = None
    if t.contact:
        for o, m in db.execute(
            select(Outreach, OutreachMessage)
            .join(OutreachMessage, OutreachMessage.outreach_id == Outreach.id)
            .where(
                Outreach.owner_id == owner_id,
                Outreach.contact_id == t.contact.id,
                OutreachMessage.state.in_(("sent", "received")),
            )
            .order_by(OutreachMessage.occurred_at)
        ):
            outreach_id = o.id
            if (m.direction, _same(m.body)) not in seen:
                name = t.name if m.direction == "inbound" else None
                lines.append(
                    Line(
                        m.id,
                        m.direction,
                        name,
                        m.occurred_at,
                        m.subject,
                        m.body,
                        False,
                        "outreach",
                        m.channel,
                    )
                )
    lines.sort(key=lambda line: line.at or _EPOCH)
    chat = db.scalar(
        select(Conversation.external_id)
        .where(Conversation.id.in_(t.conversations))
        .order_by(Conversation.last_message_at.desc().nulls_last())
        .limit(1)
    )
    url = f"https://www.linkedin.com/messaging/thread/{chat}/" if chat else None
    return Opened(t, url or (t.contact.profile_url if t.contact else None), outreach_id, lines)

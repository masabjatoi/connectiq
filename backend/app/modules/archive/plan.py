"""Turn parsed archive rows into what would be stored, without touching the database. Preview and apply both use
this, so the preview's counts are exactly what applying does."""

from dataclasses import dataclass, field
from datetime import datetime

from app.modules.archive.reader import InvitationRow, MessageRow, Person, name_key


@dataclass
class ParticipantPlan:
    key: str | None
    name: str | None
    placeholder: bool = False


@dataclass
class ConversationPlan:
    external_id: str
    title: str | None = None
    folder: str | None = None
    first_at: datetime | None = None
    last_at: datetime | None = None
    messages: list[MessageRow] = field(default_factory=list)
    participants: list[ParticipantPlan] = field(default_factory=list)


def owner_names(messages: list[MessageRow], owner_key: str | None) -> set[str]:
    """The names the owner appears under (from messages they sent with their profile URL)."""
    return {n for m in messages if owner_key and m.sender.key == owner_key if (n := name_key(m.sender.name))}


def is_owner(p: Person, owner_key: str | None, own_names: set[str]) -> bool:
    if p.key:
        return p.key == owner_key
    return name_key(p.name) in own_names


def direction(m: MessageRow, owner_key: str | None, own_names: set[str]) -> str:
    return "outbound" if is_owner(m.sender, owner_key, own_names) else "inbound"


def conversations(messages: list[MessageRow], owner_key: str | None) -> list[ConversationPlan]:
    own = owner_names(messages, owner_key)
    plans: dict[str, ConversationPlan] = {}
    for m in messages:
        c = plans.setdefault(m.conversation_id, ConversationPlan(m.conversation_id))
        c.messages.append(m)
        c.title = c.title or m.title
        c.folder = c.folder or m.folder
        if m.sent_at:
            c.first_at = min(filter(None, (c.first_at, m.sent_at)))
            c.last_at = max(filter(None, (c.last_at, m.sent_at)))
    for c in plans.values():
        by_key: dict[str, ParticipantPlan] = {}
        by_name: dict[str, ParticipantPlan] = {}
        for m in c.messages:
            for p in (m.sender, *m.recipients):
                if is_owner(p, owner_key, own):
                    continue
                if p.key:
                    existing = by_key.get(p.key)
                    if existing is None:
                        by_key[p.key] = ParticipantPlan(p.key, p.name)
                    elif not existing.name and p.name:
                        existing.name = p.name
                elif (n := name_key(p.name)) and n not in by_name:
                    by_name[n] = ParticipantPlan(None, p.name)
        # A name-only mention of someone who also appears with a URL in the same conversation is that person.
        keyed_names = {name_key(p.name) for p in by_key.values()}
        c.participants = [*by_key.values(), *(p for n, p in by_name.items() if n not in keyed_names)]
        if not c.participants:
            c.participants = [ParticipantPlan(None, None, placeholder=True)]
    return list(plans.values())


def counterpart(inv: InvitationRow, owner_key: str | None) -> Person:
    """The other person of an invitation: the invitee of one you sent, the inviter of one you received."""
    if owner_key:
        if inv.inviter.key == owner_key:
            return inv.invitee
        if inv.invitee.key == owner_key:
            return inv.inviter
    return inv.invitee if inv.direction == "outgoing" else inv.inviter

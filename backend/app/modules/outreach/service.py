"""Outreach records, approval-bound drafts, logging what you sent and received, and follow-ups you set yourself.

ConnectIQ never sends a message. A draft must be approved by you, and only an approved draft can be marked as sent
(meaning: you sent it yourself, outside the app). Sent messages and replies are also written to the contact history
(Phase 5), so the person's status, last-contacted date and the dashboard stay in step.

ConnectIQ never schedules or suggests a follow-up. Someone who hasn't answered isn't written to again unless you
give a real reason (`follow_up_reason`), optionally with a date to do it on.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError, not_found
from app.modules.connections.filters import escape_like
from app.modules.contacts.models import Contact
from app.modules.events.service import emit
from app.modules.outreach import templates
from app.modules.outreach.models import FINISHED, Outreach, OutreachMessage
from app.modules.people import service as people
from app.modules.people.models import Person
from app.modules.people.schemas import ContactEventIn

WAITING = ("contacted", "awaiting_response")
# Statuses you can set yourself; the others follow from drafting, approving, sending and replies.
MANUAL_STATUSES = (
    "researching",
    "contacted",
    "awaiting_response",
    "replied",
    "interested",
    "not_interested",
    "meeting_scheduled",
    "opportunity_identified",
    "closed",
    "do_not_contact",
)
PLACEHOLDER = re.compile(r"\[[^\]\n]{1,80}\]")
MAX_BODY = 8000


def _now() -> datetime:
    return datetime.now(UTC)


# --- Reading ---------------------------------------------------------------------------------------------------


def get(db: Session, owner_id: uuid.UUID, outreach_id: uuid.UUID) -> Outreach:
    o = db.scalars(select(Outreach).where(Outreach.id == outreach_id, Outreach.owner_id == owner_id)).first()
    if o is None:
        raise not_found()
    return o


def _contact(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID) -> Contact:
    c = db.scalars(select(Contact).where(Contact.id == contact_id, Contact.owner_id == owner_id)).first()
    if c is None:
        raise not_found()
    return c


def messages(db: Session, outreach_id: uuid.UUID) -> list[OutreachMessage]:
    return list(
        db.scalars(
            select(OutreachMessage)
            .where(OutreachMessage.outreach_id == outreach_id)
            .order_by(OutreachMessage.created_at, OutreachMessage.id)
        )
    )


def effective_status(o: Outreach, today: date) -> str:
    """'Follow-up due' is not stored: it's a waiting record whose follow-up date has come."""
    if o.status in WAITING and o.next_follow_up_on is not None and o.next_follow_up_on <= today:
        return "follow_up_due"
    return o.status


def reply_detected(o: Outreach, c: Contact) -> datetime | None:
    """The LinkedIn archive shows a message from them after you last contacted them, and you haven't logged it."""
    if o.status not in WAITING or c.last_reply_at is None:
        return None
    after_contact = o.last_contacted_at is None or c.last_reply_at > o.last_contacted_at
    not_logged = o.last_response_at is None or c.last_reply_at > o.last_response_at
    return c.last_reply_at if after_contact and not_logged else None


def unanswered(o: Outreach) -> bool:
    """You wrote last and they haven't answered."""
    if o.last_contacted_at is None:
        return False
    return o.last_response_at is None or o.last_response_at < o.last_contacted_at


def next_step(o: Outreach, today: date, has_draft: bool) -> str:
    """One suggestion. You decide; ConnectIQ never contacts anyone."""
    status = effective_status(o, today)
    if status == "do_not_contact":
        return "Don't contact this person."
    if status in ("not_interested", "closed"):
        return "Nothing to do: this outreach is finished."
    if status in ("not_contacted", "researching"):
        return "Check what you know about them, then write a draft." if not has_draft else "Review the draft."
    if status == "awaiting_approval":
        return "Read the draft, fill in anything in [brackets], and approve it."
    if status == "draft_ready":
        return "Send the approved message yourself, then mark it as sent here."
    if status == "follow_up_due":
        return f"You planned to write again: {o.follow_up_reason or 'no reason noted'}"
    if status in WAITING:
        if o.next_follow_up_on:
            why = f": {o.follow_up_reason}" if o.follow_up_reason else "."
            return f"You plan to write again on {o.next_follow_up_on.isoformat()}{why}"
        return "Nothing to do. If they answer, log their reply here."
    if status == "replied":
        return "Reply to them."
    if status == "interested":
        return "They're interested: answer them and agree on what happens next."
    if status == "meeting_scheduled":
        return "Prepare for the meeting, and log what came of it."
    if status == "opportunity_identified":
        return "Track the opportunity and agree on the next step."
    return "Decide on the next step."


@dataclass
class ListFilters:
    status: str | None = None
    purpose: str | None = None
    contact_id: uuid.UUID | None = None
    q: str | None = None
    open_only: bool = False
    opportunity_id: uuid.UUID | None = None


def list_outreach(
    db: Session, owner_id: uuid.UUID, f: ListFilters, today: date, offset: int, limit: int
) -> tuple[list[tuple[Outreach, Contact]], int]:
    conditions: list[Any] = [Outreach.owner_id == owner_id]
    if f.status == "follow_up_due":
        conditions += [Outreach.status.in_(WAITING), Outreach.next_follow_up_on <= today]
    elif f.status in WAITING:
        conditions += [
            Outreach.status == f.status,
            or_(Outreach.next_follow_up_on.is_(None), Outreach.next_follow_up_on > today),
        ]
    elif f.status:
        conditions.append(Outreach.status == f.status)
    if f.purpose:
        conditions.append(Outreach.purpose == f.purpose)
    if f.contact_id:
        conditions.append(Outreach.contact_id == f.contact_id)
    if f.opportunity_id:
        conditions.append(Outreach.opportunity_id == f.opportunity_id)
    if f.open_only:
        conditions.append(Outreach.status.not_in(FINISHED))
    if f.q:
        conditions.append(Contact.search_text.like(f"%{escape_like(f.q.strip().lower())}%", escape="\\"))
    base = select(Outreach, Contact).join(Contact, Contact.id == Outreach.contact_id).where(and_(*conditions))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(
        base.order_by(Outreach.next_follow_up_on.asc().nulls_last(), Outreach.updated_at.desc(), Outreach.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [(r[0], r[1]) for r in rows], total


def counts_by_status(db: Session, owner_id: uuid.UUID, today: date) -> dict[str, int]:
    out: dict[str, int] = {}
    for o_status, due, n in db.execute(
        select(
            Outreach.status,
            and_(Outreach.status.in_(WAITING), Outreach.next_follow_up_on <= today),
            func.count(),
        )
        .where(Outreach.owner_id == owner_id)
        .group_by(text("1"), text("2"))
    ):
        key = "follow_up_due" if due else o_status
        out[key] = out.get(key, 0) + n
    return out


# --- Writing ---------------------------------------------------------------------------------------------------


def _blocked(db: Session, owner_id: uuid.UUID, c: Contact) -> bool:
    person_status = db.scalar(
        select(Person.status).where(Person.owner_id == owner_id, Person.contact_id == c.id)
    )
    if person_status == "do_not_contact":
        return True
    return bool(
        db.scalar(
            select(func.count())
            .select_from(Outreach)
            .where(Outreach.contact_id == c.id, Outreach.status == "do_not_contact")
        )
    )


def never_answered(db: Session, owner_id: uuid.UUID, c: Contact) -> bool:
    """You wrote to them (on LinkedIn, or through outreach) and they have never written back."""
    if c.messages_received:
        return False
    if c.messages_sent:
        return True
    sent, received = db.execute(
        select(func.count(Outreach.last_contacted_at), func.count(Outreach.last_response_at)).where(
            Outreach.owner_id == owner_id, Outreach.contact_id == c.id
        )
    ).one()
    return bool(sent) and not received


def _log_history(
    db: Session, owner_id: uuid.UUID, c: Contact, o: Outreach, when: datetime, direction: str, body: str
) -> None:
    """Mirror into the contact history (Phase 5) when the person has a profile URL to key it by."""
    if not c.profile_key:
        return
    summary = " ".join(body.split())[:280] or None
    people.add_event(
        db,
        owner_id,
        c.profile_key,
        ContactEventIn(occurred_on=when.date(), channel=o.channel, direction=direction, summary=summary),
    )


def _set_person_do_not_contact(db: Session, owner_id: uuid.UUID, c: Contact) -> None:
    if not c.profile_key:
        return
    person = people.find(db, owner_id, c.profile_key)
    if person is None:
        person = people.new_person(db, owner_id, c.profile_key)
    person.status = "do_not_contact"


def create(
    db: Session,
    owner_id: uuid.UUID,
    contact_id: uuid.UUID,
    *,
    purpose: str,
    channel: str,
    objective_key: str | None,
    notes: str | None,
    with_draft: bool,
    today: date,
    opportunity_id: uuid.UUID | None = None,
    reason: str | None = None,
    already_happened: bool = False,  # logging a message after the fact: nothing left to prevent
) -> Outreach:
    c = _contact(db, owner_id, contact_id)
    _check_opportunity(db, owner_id, opportunity_id)
    if _blocked(db, owner_id, c):
        raise ConflictError("outreach.do_not_contact", "You marked this person as not to be contacted.")
    existing = db.scalar(
        select(Outreach.id).where(
            Outreach.owner_id == owner_id,
            Outreach.contact_id == c.id,
            Outreach.purpose == purpose,
            Outreach.status.not_in(FINISHED),
        )
    )
    if existing is not None:
        raise ConflictError(
            "outreach.duplicate",
            "You already have open outreach with this person for this purpose. Continue that one instead.",
            details={"outreach_id": str(existing)},
        )
    if not already_happened and not reason and never_answered(db, owner_id, c):
        raise ConflictError(
            "outreach.unanswered",
            "They never answered your last message. Only write again if you have a real reason.",
        )
    o = Outreach(
        owner_id=owner_id,
        contact_id=c.id,
        purpose=purpose,
        channel=channel,
        objective_key=objective_key,
        notes=notes,
        status="researching",
        opportunity_id=opportunity_id,
        follow_up_reason=reason,
    )
    db.add(o)
    db.flush()
    if with_draft:
        text_ = templates.write_again(c, reason) if reason else templates.first_message(purpose, c)
        _add_draft(db, owner_id, o, text_, None, "template")
    db.commit()
    emit(db, owner_id, "outreach.updated", {"outreach_id": str(o.id)})
    return o


def _require_open(o: Outreach) -> None:
    if o.status in FINISHED:
        raise ConflictError(
            "outreach.finished", "This outreach is finished. Reopen it by changing its status first."
        )


def _add_draft(
    db: Session, owner_id: uuid.UUID, o: Outreach, body: str, subject: str | None, source: str
) -> OutreachMessage:
    m = OutreachMessage(
        owner_id=owner_id,
        outreach_id=o.id,
        direction="outbound",
        channel=o.channel,
        state="draft",
        subject=subject,
        body=body,
        source=source,
    )
    db.add(m)
    o.status = "awaiting_approval"
    db.flush()
    return m


def add_draft(
    db: Session,
    owner_id: uuid.UUID,
    outreach_id: uuid.UUID,
    body: str | None,
    subject: str | None,
    today: date,
) -> OutreachMessage:
    """A new draft: your text, or a starting point. If they haven't answered, you need a reason to write again."""
    o = get(db, owner_id, outreach_id)
    _require_open(o)
    if unanswered(o) and not o.follow_up_reason:
        raise ConflictError(
            "outreach.unanswered",
            "They haven't answered your last message. Only write again if you have a real reason: add it first.",
        )
    c = _contact(db, owner_id, o.contact_id)
    if body is None:
        if o.follow_up_reason:
            body = templates.write_again(c, o.follow_up_reason)
        elif o.last_contacted_at:
            body = templates.answer(c)
        else:
            body = templates.first_message(o.purpose, c)
        source = "template"
    else:
        source = "manual"
    m = _add_draft(db, owner_id, o, body, subject, source)
    db.commit()
    return m


def _message(db: Session, owner_id: uuid.UUID, o: Outreach, message_id: uuid.UUID) -> OutreachMessage:
    m = db.scalars(
        select(OutreachMessage).where(
            OutreachMessage.id == message_id,
            OutreachMessage.outreach_id == o.id,
            OutreachMessage.owner_id == owner_id,
        )
    ).first()
    if m is None:
        raise not_found()
    return m


def edit_draft(
    db: Session,
    owner_id: uuid.UUID,
    outreach_id: uuid.UUID,
    message_id: uuid.UUID,
    body: str,
    subject: str | None,
) -> OutreachMessage:
    """Editing an approved draft takes the approval away: you approve the text that goes out."""
    o = get(db, owner_id, outreach_id)
    _require_open(o)
    m = _message(db, owner_id, o, message_id)
    if m.state not in ("draft", "approved"):
        raise ConflictError(
            "outreach.not_a_draft",
            "Only drafts can be edited; sent and received messages are kept as they were.",
        )
    m.body, m.subject, m.source = body, subject, "manual"  # once edited, it is your text
    if m.state == "approved":
        m.state, m.approved_at = "draft", None
    o.status = "awaiting_approval"
    db.commit()
    return m


def approve(
    db: Session, owner_id: uuid.UUID, outreach_id: uuid.UUID, message_id: uuid.UUID
) -> OutreachMessage:
    o = get(db, owner_id, outreach_id)
    _require_open(o)
    m = _message(db, owner_id, o, message_id)
    if m.state != "draft":
        raise ConflictError("outreach.not_a_draft", "Only a draft can be approved.")
    if PLACEHOLDER.search(m.body) or (m.subject and PLACEHOLDER.search(m.subject)):
        raise UnprocessableError(
            "outreach.placeholders",
            "Replace the parts in [square brackets] with your own words before approving.",
        )
    if not m.body.strip():
        raise UnprocessableError("outreach.empty", "The message is empty.")
    m.state, m.approved_at = "approved", _now()
    o.status = "draft_ready"
    db.commit()
    emit(db, owner_id, "outreach.updated", {"outreach_id": str(outreach_id)})
    return m


def delete_draft(db: Session, owner_id: uuid.UUID, outreach_id: uuid.UUID, message_id: uuid.UUID) -> None:
    o = get(db, owner_id, outreach_id)
    m = _message(db, owner_id, o, message_id)
    if m.state not in ("draft", "approved"):
        raise ConflictError(
            "outreach.not_a_draft", "Sent and received messages are kept; only drafts can be deleted."
        )
    db.delete(m)
    db.flush()
    if o.status in ("awaiting_approval", "draft_ready"):
        left = [x for x in messages(db, o.id) if x.state in ("draft", "approved")]
        if any(x.state == "draft" for x in left):
            o.status = "awaiting_approval"
        elif left:
            o.status = "draft_ready"
        else:
            o.status = "awaiting_response" if o.last_contacted_at else "researching"
    db.commit()


def _clear_follow_up(o: Outreach) -> None:
    """A plan to write again is used up by the message it was for, or by their reply."""
    o.next_follow_up_on = o.follow_up_reason = None


def mark_sent(
    db: Session, owner_id: uuid.UUID, outreach_id: uuid.UUID, message_id: uuid.UUID, sent_at: datetime | None
) -> OutreachMessage:
    """You sent this approved message yourself. Records it and updates the history; schedules nothing."""
    o = get(db, owner_id, outreach_id)
    _require_open(o)
    c = _contact(db, owner_id, o.contact_id)
    if _blocked(db, owner_id, c):
        raise ConflictError("outreach.do_not_contact", "You marked this person as not to be contacted.")
    m = _message(db, owner_id, o, message_id)
    if m.state != "approved":
        raise ConflictError("outreach.not_approved", "Approve the draft before marking it as sent.")
    when = sent_at or _now()
    if when > _now() + timedelta(minutes=5):
        raise UnprocessableError("outreach.future", "A message can't have been sent in the future.")
    already_sent = any(x.state == "sent" for x in messages(db, o.id))
    m.state, m.occurred_at = "sent", when
    if already_sent:
        o.follow_up_count += 1
    o.last_contacted_at = max(o.last_contacted_at, when) if o.last_contacted_at else when
    o.status = "awaiting_response"
    _clear_follow_up(o)
    _log_history(db, owner_id, c, o, when, "outbound", m.body)
    db.commit()
    emit(db, owner_id, "outreach.updated", {"outreach_id": str(outreach_id)})
    return m


def log_reply(
    db: Session,
    owner_id: uuid.UUID,
    outreach_id: uuid.UUID,
    *,
    body: str,
    received_at: datetime | None,
    response: str,
) -> OutreachMessage:
    """They replied. Their message is kept as written; the follow-up date is cleared."""
    o = get(db, owner_id, outreach_id)
    c = _contact(db, owner_id, o.contact_id)
    when = received_at or _now()
    m = OutreachMessage(
        owner_id=owner_id,
        outreach_id=o.id,
        direction="inbound",
        channel=o.channel,
        state="received",
        body=body,
        source="manual",
        occurred_at=when,
    )
    db.add(m)
    o.last_response_at = max(o.last_response_at, when) if o.last_response_at else when
    o.response = response
    if o.status not in ("do_not_contact",):
        o.status = {"positive": "interested", "negative": "not_interested"}.get(response, "replied")
        if o.status == "not_interested":
            o.closed_at = _now()
    _clear_follow_up(o)
    _log_history(db, owner_id, c, o, when, "inbound", body)
    db.commit()
    emit(db, owner_id, "outreach.updated", {"outreach_id": str(outreach_id)})
    return m


def log_message(
    db: Session,
    owner_id: uuid.UUID,
    contact_id: uuid.UUID,
    *,
    purpose: str,
    channel: str,
    direction: str,
    body: str,
    occurred_at: datetime | None,
    response: str,
    subject: str | None,
    today: date,
    opportunity_id: uuid.UUID | None = None,
) -> tuple[Outreach, OutreachMessage]:
    """An email or message already sent (by you) or received, logged after the fact.

    It goes into the person's open outreach for that purpose, or starts one, so the same conversation is never
    tracked twice. A message you sent yourself counts as approved by you.
    """
    when = occurred_at or _now()
    if when > _now() + timedelta(minutes=5):
        raise UnprocessableError("outreach.future", "A message can't be in the future.")
    c = _contact(db, owner_id, contact_id)
    open_id = db.scalar(
        select(Outreach.id).where(
            Outreach.owner_id == owner_id,
            Outreach.contact_id == c.id,
            Outreach.purpose == purpose,
            Outreach.status.not_in(FINISHED),
        )
    )
    if open_id is None:
        o = create(
            db,
            owner_id,
            c.id,
            purpose=purpose,
            channel=channel,
            objective_key=None,
            notes=None,
            with_draft=False,
            today=today,
            opportunity_id=opportunity_id,
            already_happened=True,
        )
    else:
        o = get(db, owner_id, open_id)
        if opportunity_id is not None and o.opportunity_id is None:
            _check_opportunity(db, owner_id, opportunity_id)
            o.opportunity_id = opportunity_id
    if direction == "inbound":
        m = log_reply(db, owner_id, o.id, body=body, received_at=when, response=response)
        m.subject = subject
        db.commit()
        return o, m
    if _blocked(db, owner_id, c):
        raise ConflictError("outreach.do_not_contact", "You marked this person as not to be contacted.")
    already_sent = any(x.state == "sent" for x in messages(db, o.id))
    m = OutreachMessage(
        owner_id=owner_id,
        outreach_id=o.id,
        direction="outbound",
        channel=channel,
        state="sent",
        subject=subject,
        body=body,
        source="manual",
        approved_at=when,
        occurred_at=when,
    )
    db.add(m)
    if already_sent:
        o.follow_up_count += 1
    o.last_contacted_at = max(o.last_contacted_at, when) if o.last_contacted_at else when
    if o.status not in ("replied", "interested", "meeting_scheduled", "opportunity_identified"):
        o.status = "awaiting_response"
    _clear_follow_up(o)
    _log_history(db, owner_id, c, o, when, "outbound", body)
    db.commit()
    emit(db, owner_id, "outreach.updated", {"outreach_id": str(o.id)})
    return o, m


def _check_opportunity(db: Session, owner_id: uuid.UUID, opportunity_id: uuid.UUID | None) -> None:
    from app.modules.career.models import Opportunity

    if (
        opportunity_id is not None
        and db.scalar(
            select(Opportunity.id).where(Opportunity.id == opportunity_id, Opportunity.owner_id == owner_id)
        )
        is None
    ):
        raise not_found()


def update(db: Session, owner_id: uuid.UUID, outreach_id: uuid.UUID, values: dict[str, Any]) -> Outreach:
    o = get(db, owner_id, outreach_id)
    if "opportunity_id" in values:
        _check_opportunity(db, owner_id, values["opportunity_id"])
    if "next_follow_up_on" in values:
        if values["next_follow_up_on"] is None:
            values["follow_up_reason"] = None
        elif not values.get("follow_up_reason", o.follow_up_reason):
            raise UnprocessableError(
                "outreach.follow_up_reason", "Say why you'd write to them again; a date alone isn't a reason."
            )
    elif "follow_up_reason" in values and not values["follow_up_reason"]:
        values["next_follow_up_on"] = None
    status = values.pop("status", None)
    if status is not None and status != o.status:
        if status not in MANUAL_STATUSES:
            raise UnprocessableError(
                "outreach.status", "That status follows from drafting and sending; it can't be set directly."
            )
        o.status = status
        if status in FINISHED:
            o.closed_at = _now()
            _clear_follow_up(o)
        else:
            o.closed_at = None
        if status == "do_not_contact":
            _set_person_do_not_contact(db, owner_id, _contact(db, owner_id, o.contact_id))
    for k, v in values.items():
        setattr(o, k, v)
    db.commit()
    emit(db, owner_id, "outreach.updated", {"outreach_id": str(o.id)})
    return o


def delete(db: Session, owner_id: uuid.UUID, outreach_id: uuid.UUID) -> None:
    """Only an outreach where nothing was sent or received can be deleted; otherwise close it."""
    o = get(db, owner_id, outreach_id)
    if any(m.state in ("sent", "received") for m in messages(db, o.id)):
        raise ConflictError(
            "outreach.has_history", "Messages were exchanged here; close it instead so the history stays."
        )
    db.delete(o)
    db.commit()


# --- Follow-ups ------------------------------------------------------------------------------------------------


@dataclass
class FollowUp:
    kind: str  # outreach | saved_date | needs_reply | reply_detected
    contact_id: uuid.UUID
    full_name: str | None
    position: str | None
    company_name: str | None
    due_on: date | None
    outreach_id: uuid.UUID | None
    purpose: str | None
    follow_up_count: int
    note: str


def follow_ups(
    db: Session, owner_id: uuid.UUID, today: date, horizon_days: int = 7
) -> dict[str, list[FollowUp]]:
    """Dates you set yourself (on outreach or on a person): overdue, due today and upcoming. Also replies the
    LinkedIn archive shows that you haven't logged, and conversations where they wrote last."""
    horizon = today + timedelta(days=horizon_days)
    groups: dict[str, list[FollowUp]] = {
        "overdue": [],
        "today": [],
        "upcoming": [],
        "reply_detected": [],
        "needs_reply": [],
    }

    def bucket(d: date) -> str | None:
        if d < today:
            return "overdue"
        if d == today:
            return "today"
        if d <= horizon:
            return "upcoming"
        return None

    rows = db.execute(
        select(Outreach, Contact)
        .join(Contact, Contact.id == Outreach.contact_id)
        .where(Outreach.owner_id == owner_id, Outreach.status.not_in(FINISHED))
    ).all()
    with_outreach: set[uuid.UUID] = set()
    for o, c in rows:
        with_outreach.add(c.id)
        detected = reply_detected(o, c)
        if detected:
            groups["reply_detected"].append(
                FollowUp(
                    "reply_detected",
                    c.id,
                    c.full_name,
                    c.position,
                    c.company_name,
                    detected.date(),
                    o.id,
                    o.purpose,
                    o.follow_up_count,
                    f"Your LinkedIn archive shows a message from them on {detected.date().isoformat()}. Log it as their reply.",
                )
            )
            continue
        if o.status in WAITING and o.next_follow_up_on:
            b = bucket(o.next_follow_up_on)
            if b:
                groups[b].append(
                    FollowUp(
                        "outreach",
                        c.id,
                        c.full_name,
                        c.position,
                        c.company_name,
                        o.next_follow_up_on,
                        o.id,
                        o.purpose,
                        o.follow_up_count,
                        next_step(o, today, False),
                    )
                )

    saved = db.execute(
        select(Person, Contact)
        .join(Contact, Contact.id == Person.contact_id)
        .where(
            Person.owner_id == owner_id,
            Person.next_follow_up.is_not(None),
            Person.next_follow_up <= horizon,
            Person.status.not_in(("do_not_contact", "not_interested")),
        )
    ).all()
    for p, c in saved:
        b = bucket(p.next_follow_up)  # type: ignore[arg-type]
        if b:
            groups[b].append(
                FollowUp(
                    "saved_date",
                    c.id,
                    c.full_name,
                    c.position,
                    c.company_name,
                    p.next_follow_up,
                    None,
                    None,
                    0,
                    "A follow-up date you saved on this person.",
                )
            )

    # They wrote last (from the archive), with no open outreach tracking it.
    wrote_last = db.execute(
        select(Contact)
        .outerjoin(Person, Person.contact_id == Contact.id)
        .where(
            Contact.owner_id == owner_id,
            Contact.last_reply_at.is_not(None),
            Contact.last_reply_at >= Contact.last_message_at,
            Contact.last_reply_at >= datetime.combine(today - timedelta(days=180), datetime.min.time(), UTC),
            or_(Person.status.is_(None), Person.status.not_in(("do_not_contact", "not_interested"))),
        )
        .order_by(Contact.last_reply_at.desc())
        .limit(50)
    ).scalars()
    for c in wrote_last:
        if c.id in with_outreach:
            continue
        groups["needs_reply"].append(
            FollowUp(
                "needs_reply",
                c.id,
                c.full_name,
                c.position,
                c.company_name,
                c.last_reply_at.date() if c.last_reply_at else None,
                None,
                None,
                0,
                "Their message is the latest in your LinkedIn conversation.",
            )
        )
    for g in ("overdue", "today", "upcoming"):
        groups[g].sort(key=lambda f: (f.due_on or today, f.full_name or ""))
    return groups

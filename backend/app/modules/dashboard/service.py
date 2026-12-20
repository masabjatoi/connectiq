"""Dashboard numbers. Every number is a count over the owner's own records; nothing is estimated or hardcoded."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel
from sqlalchemy import distinct, func, select, text
from sqlalchemy.orm import Session

from app.modules.archive.models import Conversation, Invitation, MatchReview, Message
from app.modules.contacts.models import FIELD_STATES, FIELDS, Company, Contact, ContactFact, ImportBatch
from app.modules.contacts.service import latest_batch_id
from app.modules.outreach.models import FINISHED as OUTREACH_FINISHED
from app.modules.outreach.models import Outreach as OutreachRecord
from app.modules.outreach.models import OutreachMessage
from app.modules.people.models import ContactEvent, Person

_CLOSED = ("not_interested", "do_not_contact")


class LatestImport(BaseModel):
    id: uuid.UUID
    source_filename: str | None
    uploaded_at: datetime | None
    applied_at: datetime
    rows: int
    contacts_new: int
    contacts_existing: int
    rows_unlinked: int


class Network(BaseModel):
    contacts: int
    in_latest_import: int
    new_in_latest_import: int
    not_in_latest_import: int
    companies: int
    with_email: int
    with_country: int
    with_your_details: int  # at least one value you entered or confirmed
    with_conflicts: int


class Outreach(BaseModel):
    """From the saved details and contact history you logged (Phase 5)."""

    people_with_saved_details: int
    contacts_logged: int  # entries in contact history
    people_contacted: int
    people_replied: int
    follow_ups_due: int
    # Outreach CRM (Phase 9).
    outreach_open: int = 0
    outreach_messages_sent: int = 0
    outreach_replies: int = 0
    outreach_people_contacted: int = 0
    outreach_people_replied: int = 0
    response_rate: float | None = None  # people who replied / people contacted, through outreach
    follow_ups_overdue: int = 0
    outreach_follow_ups_due: int = 0
    drafts_awaiting_approval: int = 0
    meetings_scheduled: int = 0
    opportunities_identified: int = 0


class Messages(BaseModel):
    """From the imported LinkedIn archive (Phase 7)."""

    messages_sent: int
    messages_received: int
    conversations: int
    people_messaged: int  # contacts in at least one conversation
    people_who_replied: int  # contacts who sent at least one message
    invitations_sent: int
    invitations_received: int
    to_review: int  # people in conversations not yet linked to a contact


class DashboardOut(BaseModel):
    network: Network
    field_states: dict[str, dict[str, int]]  # field -> state -> contacts
    outreach: Outreach
    messages: Messages
    latest_import: LatestImport | None
    imports: int


def _count(db: Session, stmt: object) -> int:
    return int(db.scalar(stmt) or 0)  # type: ignore[call-overload]


def dashboard(db: Session, owner_id: uuid.UUID, today: date) -> DashboardOut:
    mine = Contact.owner_id == owner_id
    latest = latest_batch_id(db, owner_id)
    in_latest = (
        _count(db, select(func.count()).where(mine, Contact.last_seen_batch_id == latest)) if latest else 0
    )
    new_latest = (
        _count(db, select(func.count()).where(mine, Contact.first_seen_batch_id == latest)) if latest else 0
    )
    total = _count(db, select(func.count()).where(mine))

    states: dict[str, dict[str, int]] = {name: dict.fromkeys(FIELD_STATES, 0) for name in FIELDS}
    for name in FIELDS:
        for state, n in db.execute(
            select(Contact.field_status[name].astext, func.count()).where(mine).group_by(text("1"))
        ).all():
            states[name][state or "unknown"] = states[name].get(state or "unknown", 0) + int(n)
    conflicts = _count(
        db,
        select(func.count()).where(
            mine, func.jsonb_path_exists(Contact.field_status, text("'$.* ? (@ == \"conflicting\")'"))
        ),
    )
    yours = _count(
        db,
        select(func.count(distinct(ContactFact.contact_id))).where(
            ContactFact.owner_id == owner_id,
            ContactFact.source == "manual",
            ContactFact.superseded_at.is_(None),
        ),
    )
    network = Network(
        contacts=total,
        in_latest_import=in_latest,
        new_in_latest_import=new_latest,
        not_in_latest_import=total - in_latest if latest else 0,
        companies=_count(db, select(func.count()).where(Company.owner_id == owner_id)),
        with_email=_count(db, select(func.count()).where(mine, Contact.email.is_not(None))),
        with_country=_count(db, select(func.count()).where(mine, Contact.country.is_not(None))),
        with_your_details=yours,
        with_conflicts=conflicts,
    )

    events = ContactEvent.owner_id == owner_id
    outreach = Outreach(
        people_with_saved_details=_count(db, select(func.count()).where(Person.owner_id == owner_id)),
        contacts_logged=_count(db, select(func.count()).where(events)),
        people_contacted=_count(
            db,
            select(func.count(distinct(ContactEvent.contact_id))).where(
                events, ContactEvent.direction == "outbound"
            ),
        ),
        people_replied=_count(
            db,
            select(func.count(distinct(ContactEvent.contact_id))).where(
                events, ContactEvent.direction == "inbound"
            ),
        ),
        follow_ups_due=_count(
            db,
            select(func.count()).where(
                Person.owner_id == owner_id, Person.next_follow_up <= today, Person.status.not_in(_CLOSED)
            ),
        ),
    )

    o_mine = OutreachRecord.owner_id == owner_id
    m_mine = OutreachMessage.owner_id == owner_id
    open_o = OutreachRecord.status.not_in(OUTREACH_FINISHED)
    waiting = OutreachRecord.status.in_(("contacted", "awaiting_response"))
    contacted = _count(
        db,
        select(func.count(distinct(OutreachRecord.contact_id))).where(
            o_mine, OutreachRecord.last_contacted_at.is_not(None)
        ),
    )
    replied = _count(
        db,
        select(func.count(distinct(OutreachRecord.contact_id))).where(
            o_mine, OutreachRecord.last_response_at.is_not(None)
        ),
    )
    outreach.outreach_open = _count(db, select(func.count()).where(o_mine, open_o))
    outreach.outreach_messages_sent = _count(
        db, select(func.count()).where(m_mine, OutreachMessage.state == "sent")
    )
    outreach.outreach_replies = _count(
        db, select(func.count()).where(m_mine, OutreachMessage.state == "received")
    )
    outreach.outreach_people_contacted = contacted
    outreach.outreach_people_replied = replied
    outreach.response_rate = round(replied / contacted, 3) if contacted else None
    outreach.follow_ups_overdue = _count(
        db, select(func.count()).where(o_mine, waiting, OutreachRecord.next_follow_up_on < today)
    )
    outreach.outreach_follow_ups_due = _count(
        db, select(func.count()).where(o_mine, waiting, OutreachRecord.next_follow_up_on <= today)
    )
    outreach.drafts_awaiting_approval = _count(
        db, select(func.count()).where(o_mine, OutreachRecord.status == "awaiting_approval")
    )
    outreach.meetings_scheduled = _count(
        db, select(func.count()).where(o_mine, OutreachRecord.status == "meeting_scheduled")
    )
    outreach.opportunities_identified = _count(
        db, select(func.count()).where(o_mine, OutreachRecord.status == "opportunity_identified")
    )

    msgs = Message.owner_id == owner_id
    inv = Invitation.owner_id == owner_id
    messages = Messages(
        messages_sent=_count(db, select(func.count()).where(msgs, Message.direction == "outbound")),
        messages_received=_count(db, select(func.count()).where(msgs, Message.direction == "inbound")),
        conversations=_count(db, select(func.count()).where(Conversation.owner_id == owner_id)),
        people_messaged=_count(db, select(func.count()).where(mine, Contact.last_message_at.is_not(None))),
        people_who_replied=_count(db, select(func.count()).where(mine, Contact.messages_received > 0)),
        invitations_sent=_count(db, select(func.count()).where(inv, Invitation.direction == "outgoing")),
        invitations_received=_count(db, select(func.count()).where(inv, Invitation.direction == "incoming")),
        to_review=_count(
            db, select(func.count()).where(MatchReview.owner_id == owner_id, MatchReview.status == "open")
        ),
    )

    batch = db.get(ImportBatch, latest) if latest else None
    return DashboardOut(
        network=network,
        field_states=states,
        outreach=outreach,
        messages=messages,
        latest_import=(
            LatestImport(
                id=batch.id,
                source_filename=batch.source_filename,
                uploaded_at=batch.uploaded_at,
                applied_at=batch.applied_at,
                rows=batch.rows,
                contacts_new=batch.contacts_new,
                contacts_existing=batch.contacts_existing,
                rows_unlinked=batch.rows_unlinked,
            )
            if batch
            else None
        ),
        imports=_count(
            db,
            select(func.count()).where(ImportBatch.owner_id == owner_id, ImportBatch.status == "applied"),
        ),
    )

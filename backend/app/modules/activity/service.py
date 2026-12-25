"""Activities, the work view, the activity log and the report behind "what have I done, what's next?".

Nothing here copies outreach or opportunities into activities: the work view and the log read each record where it
lives and map its status (see `status.py`), so an email sent from an outreach thread or an application changed on
the Opportunities page shows up here at once, and can't be logged twice.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal

from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError, not_found
from app.modules.activity.models import KIND_LABELS, MESSAGE_KINDS, OPEN, Activity
from app.modules.activity.status import (
    UNIFIED_LABELS,
    activity_status,
    opportunity_status,
    outreach_status,
)
from app.modules.career.models import (
    APPLIED_OR_LATER,
    InterviewStage,
    Opportunity,
    SavedItem,
)
from app.modules.career.models import CLOSED as OPPORTUNITY_CLOSED
from app.modules.career.models import KINDS as OPPORTUNITY_KINDS
from app.modules.career.models import STATUSES as OPPORTUNITY_STATUSES
from app.modules.connections.filters import escape_like
from app.modules.contacts.models import Company, Contact
from app.modules.events.service import emit
from app.modules.outreach.models import (
    FINISHED,
    PURPOSE_LABELS,
    Outreach,
    OutreachMessage,
)
from app.modules.outreach.models import STATUS_LABELS as OUTREACH_STATUS_LABELS
from app.modules.people.models import ContactEvent

CHANNEL_LABELS = {
    "linkedin": "LinkedIn",
    "email": "Email",
    "call": "Call",
    "meeting": "Meeting",
    "other": "Other",
}
OPPORTUNITY_KIND_LABELS = dict(OPPORTUNITY_KINDS)
OPPORTUNITY_STATUS_LABELS = dict(OPPORTUNITY_STATUSES)
MAX_LOG_DAYS = 366
MAX_ROWS_PER_SOURCE = 3000
SECTION_LIMIT = 50


def _now() -> datetime:
    return datetime.now(UTC)


def _start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=UTC)


def _owned(db: Session, model: Any, owner_id: uuid.UUID, id_: uuid.UUID | None) -> Any:
    if id_ is None:
        return None
    row = db.scalars(select(model).where(model.id == id_, model.owner_id == owner_id)).first()
    if row is None:
        raise not_found()
    return row


def get(db: Session, owner_id: uuid.UUID, activity_id: uuid.UUID) -> Activity:
    a: Activity | None = _owned(db, Activity, owner_id, activity_id)
    if a is None:
        raise not_found()
    return a


# --- Saving ----------------------------------------------------------------------------------------------------


def _norm(title: str) -> str:
    return " ".join(title.lower().split())


def _duplicate(db: Session, owner_id: uuid.UUID, a: Activity) -> uuid.UUID | None:
    """An open activity of the same kind, with the same title, about the same records."""
    if a.status not in OPEN:
        return None
    same = [
        Activity.owner_id == owner_id,
        Activity.kind == a.kind,
        Activity.status.in_(OPEN),
        func.lower(func.regexp_replace(func.trim(Activity.title), r"\s+", " ", "g")) == _norm(a.title),
    ]
    for col, value in (
        (Activity.contact_id, a.contact_id),
        (Activity.company_id, a.company_id),
        (Activity.opportunity_id, a.opportunity_id),
        (Activity.outreach_id, a.outreach_id),
    ):
        same.append(col.is_(None) if value is None else col == value)
    if a.id is not None:
        same.append(Activity.id != a.id)
    found: uuid.UUID | None = db.scalar(select(Activity.id).where(*same).limit(1))
    return found


def save_activity(
    db: Session,
    owner_id: uuid.UUID,
    values: dict[str, Any],
    activity_id: uuid.UUID | None = None,
) -> Activity:
    """Create (no id) or update an activity. Only the keys in `values` change on update."""
    is_new = activity_id is None
    a = Activity(owner_id=owner_id) if activity_id is None else get(db, owner_id, activity_id)
    before = None if is_new else a.status
    for key in ("kind", "title", "details", "with_name", "direction", "priority", "due_on", "follow_up_on"):
        if key in values:
            setattr(a, key, values[key])
    for key, model in (
        ("contact_id", Contact),
        ("company_id", Company),
        ("opportunity_id", Opportunity),
        ("outreach_id", Outreach),
    ):
        if key in values:
            _owned(db, model, owner_id, values[key])
            setattr(a, key, values[key])
    if "occurred_at" in values:
        a.occurred_at = values["occurred_at"]
    if a.kind is None:
        a.kind = "task"
    if not (a.title or "").strip():
        raise UnprocessableError("activity.no_title", "Give it a short title.")
    a.title = a.title.strip()
    if a.outreach_id is not None and a.contact_id is None:
        a.contact_id = db.scalar(select(Outreach.contact_id).where(Outreach.id == a.outreach_id))
    if a.kind in MESSAGE_KINDS and a.contact_id is not None and a.outreach_id is None:
        raise UnprocessableError(
            "activity.use_outreach",
            "Emails and LinkedIn messages with your contacts are kept in their outreach thread. "
            "Log it there, or use Log a message.",
        )
    if a.occurred_at is not None and a.occurred_at > _now() + timedelta(minutes=5):
        raise UnprocessableError("activity.future", "Something that happened can't be in the future.")

    status = values.get("status")
    if status is None and is_new:
        # A task is something to do; anything else you log has usually already happened.
        status = "planned" if a.kind == "task" else "completed"
    if status is not None:
        a.status = status
    if a.status == "completed":
        if before != "completed" or a.completed_at is None:
            a.completed_at = _now()
        if a.occurred_at is None:
            a.occurred_at = a.completed_at
    else:
        a.completed_at = None

    dup = _duplicate(db, owner_id, a)
    if dup is not None:
        raise ConflictError(
            "activity.duplicate",
            "You already have this open. Update that one instead.",
            details={"activity_id": str(dup)},
        )
    if is_new:
        db.add(a)
        db.flush()
    done = a.status == "completed" and before != "completed"
    emit(db, owner_id, "activity.completed" if done else "activity.saved", {"activity_id": str(a.id)})
    db.commit()
    db.refresh(a)
    return a


def delete_activity(db: Session, owner_id: uuid.UUID, activity_id: uuid.UUID) -> None:
    db.delete(get(db, owner_id, activity_id))
    db.commit()


# --- Listing ---------------------------------------------------------------------------------------------------


@dataclass
class ActivityFilters:
    kind: str | None = None
    status: str | None = None  # unified
    q: str | None = None
    contact_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    outreach_id: uuid.UUID | None = None
    open_only: bool = False
    since: date | None = None
    until: date | None = None


def _when() -> Any:
    return func.coalesce(Activity.occurred_at, Activity.created_at)


def _filters(owner_id: uuid.UUID, f: ActivityFilters, today: date) -> list[Any]:
    due = and_(Activity.follow_up_on.is_not(None), Activity.follow_up_on <= today)
    c: list[Any] = [Activity.owner_id == owner_id]
    if f.kind:
        c.append(Activity.kind == f.kind)
    if f.status == "follow_up_due":
        c += [Activity.status.in_(OPEN), due]
    elif f.status in OPEN:
        c += [
            Activity.status == f.status,
            or_(Activity.follow_up_on.is_(None), Activity.follow_up_on > today),
        ]
    elif f.status:
        c.append(Activity.status == f.status)
    if f.open_only:
        c.append(Activity.status.in_(OPEN))
    for col, value in (
        (Activity.contact_id, f.contact_id),
        (Activity.company_id, f.company_id),
        (Activity.opportunity_id, f.opportunity_id),
        (Activity.outreach_id, f.outreach_id),
    ):
        if value is not None:
            c.append(col == value)
    if f.since:
        c.append(_when() >= _start(f.since))
    if f.until:
        c.append(_when() < _start(f.until + timedelta(days=1)))
    if f.q and f.q.strip():
        like = f"%{escape_like(f.q.strip().lower())}%"
        c.append(
            or_(
                *(
                    func.lower(col).like(like, escape="\\")
                    for col in (Activity.title, Activity.details, Activity.with_name)
                )
            )
        )
    return c


def list_activities(
    db: Session, owner_id: uuid.UUID, f: ActivityFilters, today: date, offset: int, limit: int
) -> tuple[list[Activity], int]:
    where = and_(*_filters(owner_id, f, today))
    total = db.scalar(select(func.count()).select_from(Activity).where(where)) or 0
    # Open work first, soonest date first; then the rest, newest first.
    soon = func.coalesce(
        func.least(Activity.due_on, Activity.follow_up_on), Activity.due_on, Activity.follow_up_on
    )
    rows = db.scalars(
        select(Activity)
        .where(where)
        .order_by(
            Activity.status.in_(OPEN).desc(),
            soon.asc().nulls_last(),
            _when().desc(),
            Activity.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def names(
    db: Session,
    owner_id: uuid.UUID,
    contacts: set[uuid.UUID | None],
    companies: set[uuid.UUID | None],
    opportunities: set[uuid.UUID | None],
) -> dict[str, dict[uuid.UUID, str]]:
    out: dict[str, dict[uuid.UUID, str]] = {"contact": {}, "company": {}, "opportunity": {}}
    for kind, ids, model, col in (
        ("contact", contacts, Contact, Contact.full_name),
        ("company", companies, Company, Company.name),
        ("opportunity", opportunities, Opportunity, Opportunity.title),
    ):
        wanted = {i for i in ids if i}
        if wanted:
            out[kind] = {
                i: n or ""
                for i, n in db.execute(
                    select(model.id, col).where(model.owner_id == owner_id, model.id.in_(wanted))
                )
            }
    return out


# --- Work view ---------------------------------------------------------------------------------------------------


@dataclass
class WorkItem:
    source: Literal["activity", "outreach", "opportunity"]
    id: uuid.UUID
    kind: str
    kind_label: str
    title: str
    status: str  # unified
    detail_status: str  # the record's own status label
    date: date | None
    date_label: str | None
    priority: str = "normal"
    contact_id: uuid.UUID | None = None
    contact_name: str | None = None
    company_id: uuid.UUID | None = None
    company_name: str | None = None
    opportunity_id: uuid.UUID | None = None


def _activity_item(a: Activity, today: date, n: dict[str, dict[uuid.UUID, str]]) -> WorkItem:
    dates = [d for d in (a.due_on, a.follow_up_on) if d is not None]
    when = min(dates) if dates else None
    label = None
    if when is not None:
        label = "Reminder" if when == a.follow_up_on and when != a.due_on else "Due"
    return WorkItem(
        source="activity",
        id=a.id,
        kind=a.kind,
        kind_label=KIND_LABELS.get(a.kind, a.kind),
        title=a.title if not a.with_name else f"{a.title} ({a.with_name})",
        status=activity_status(a, today),
        detail_status=UNIFIED_LABELS.get(a.status, a.status),
        date=when,
        date_label=label,
        priority=a.priority,
        contact_id=a.contact_id,
        contact_name=n["contact"].get(a.contact_id) if a.contact_id else None,
        company_id=a.company_id,
        company_name=n["company"].get(a.company_id) if a.company_id else None,
        opportunity_id=a.opportunity_id,
    )


def _outreach_item(o: Outreach, c: Contact, today: date) -> WorkItem:
    status = outreach_status(o, today)
    return WorkItem(
        source="outreach",
        id=o.id,
        kind=o.channel,
        kind_label=f"Outreach · {CHANNEL_LABELS.get(o.channel, o.channel)}",
        title=f"{PURPOSE_LABELS.get(o.purpose, o.purpose)}: {c.full_name or 'someone'}",
        status=status,
        detail_status=OUTREACH_STATUS_LABELS.get(
            "follow_up_due" if status == "follow_up_due" else o.status, o.status
        ),
        date=o.next_follow_up_on,
        date_label="Write again" if o.next_follow_up_on else None,
        contact_id=c.id,
        contact_name=c.full_name,
        company_id=c.company_id,
        company_name=c.company_name,
        opportunity_id=o.opportunity_id,
    )


def _opportunity_item(o: Opportunity, today: date, contact_name: str | None) -> WorkItem:
    when, label = (o.next_action_on, "Next action") if o.next_action_on else (o.deadline, "Deadline")
    title = o.title if not o.company_name else f"{o.title}, {o.company_name}"
    if o.next_action:
        title = f"{o.next_action}: {title}"
    return WorkItem(
        source="opportunity",
        id=o.id,
        kind=o.kind,
        kind_label=OPPORTUNITY_KIND_LABELS.get(o.kind, o.kind),
        title=title,
        status=opportunity_status(o, today),
        detail_status=OPPORTUNITY_STATUS_LABELS.get(o.status, o.status),
        date=when,
        date_label=label if when else None,
        contact_id=o.contact_id,
        contact_name=contact_name,
        company_id=o.company_id,
        company_name=o.company_name,
        opportunity_id=o.id,
    )


@dataclass
class Section:
    items: list[WorkItem] = field(default_factory=list)
    total: int = 0


def open_items(db: Session, owner_id: uuid.UUID, today: date) -> list[WorkItem]:
    """Everything open: activities, outreach and opportunities, each with its unified status and next date."""
    acts = db.scalars(select(Activity).where(Activity.owner_id == owner_id, Activity.status.in_(OPEN))).all()
    n = names(
        db,
        owner_id,
        {a.contact_id for a in acts},
        {a.company_id for a in acts},
        set(),
    )
    items = [_activity_item(a, today, n) for a in acts]
    for o, c in db.execute(
        select(Outreach, Contact)
        .join(Contact, Contact.id == Outreach.contact_id)
        .where(Outreach.owner_id == owner_id, Outreach.status.not_in(FINISHED))
    ).all():
        items.append(_outreach_item(o, c, today))
    opps = db.scalars(
        select(Opportunity).where(
            Opportunity.owner_id == owner_id, Opportunity.status.not_in(OPPORTUNITY_CLOSED)
        )
    ).all()
    people = names(db, owner_id, {o.contact_id for o in opps}, set(), set())["contact"]
    items += [_opportunity_item(o, today, people.get(o.contact_id) if o.contact_id else None) for o in opps]
    return items


def work(db: Session, owner_id: uuid.UUID, today: date, horizon_days: int = 7) -> dict[str, Section]:
    """Overdue, due today, coming up, in progress, waiting for a response, and planned with no date."""
    sections = {k: Section() for k in ("overdue", "today", "upcoming", "in_progress", "waiting", "planned")}
    horizon = today + timedelta(days=horizon_days)
    for item in open_items(db, owner_id, today):
        if item.date is not None and item.date < today:
            key = "overdue"
        elif item.date == today:
            key = "today"
        elif item.date is not None and item.date <= horizon:
            key = "upcoming"
        elif item.status == "in_progress":
            key = "in_progress"
        elif item.status == "waiting":
            key = "waiting"
        elif item.source == "activity" or item.status == "planned":
            key = "planned"
        else:
            continue
        sections[key].items.append(item)
    rank = {"high": 0, "normal": 1, "low": 2}
    for s in sections.values():
        s.items.sort(key=lambda i: (i.date or date.max, rank.get(i.priority, 1), i.title.lower()))
        s.total = len(s.items)
        s.items = s.items[:SECTION_LIMIT]
    return sections


# --- Activity log ------------------------------------------------------------------------------------------------

LOG_SOURCES = ("activity", "message", "found", "applied", "stage", "saved", "history")


@dataclass
class LogEntry:
    at: datetime
    source: str
    record_id: uuid.UUID  # what to open: the activity, outreach, opportunity, saved item or contact
    kind_label: str
    title: str
    detail: str | None = None
    direction: str | None = None
    status: str | None = None
    contact_id: uuid.UUID | None = None
    contact_name: str | None = None
    company_id: uuid.UUID | None = None
    company_name: str | None = None
    opportunity_id: uuid.UUID | None = None


@dataclass
class LogFilters:
    since: date
    until: date
    sources: tuple[str, ...] = LOG_SOURCES
    contact_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    q: str | None = None


def _short(text: str | None, n: int = 240) -> str | None:
    if not text:
        return None
    one = " ".join(text.split())
    return one if len(one) <= n else one[: n - 1] + "…"


def activity_log(
    db: Session, owner_id: uuid.UUID, today: date, f: LogFilters, offset: int, limit: int
) -> tuple[list[LogEntry], int]:
    if f.until < f.since or (f.until - f.since).days > MAX_LOG_DAYS:
        raise UnprocessableError("activity.range", f"Choose a range of at most {MAX_LOG_DAYS} days.")
    lo, hi = _start(f.since), _start(f.until + timedelta(days=1))
    out: list[LogEntry] = []
    company_contacts: set[uuid.UUID] | None = None
    if f.company_id is not None:
        company_contacts = set(
            db.scalars(
                select(Contact.id).where(Contact.owner_id == owner_id, Contact.company_id == f.company_id)
            )
        )

    if "activity" in f.sources:
        acts = db.scalars(
            select(Activity)
            .where(
                *_filters(
                    owner_id,
                    ActivityFilters(
                        contact_id=f.contact_id,
                        company_id=None,
                        opportunity_id=f.opportunity_id,
                        since=f.since,
                        until=f.until,
                    ),
                    today,
                )
            )
            .limit(MAX_ROWS_PER_SOURCE)
        ).all()
        if company_contacts is not None:
            acts = [a for a in acts if a.company_id == f.company_id or a.contact_id in company_contacts]
        n = names(
            db,
            owner_id,
            {a.contact_id for a in acts},
            {a.company_id for a in acts},
            {a.opportunity_id for a in acts},
        )
        for a in acts:
            out.append(
                LogEntry(
                    at=a.occurred_at or a.created_at,
                    source="activity",
                    record_id=a.id,
                    kind_label=KIND_LABELS.get(a.kind, a.kind),
                    title=a.title if not a.with_name else f"{a.title} ({a.with_name})",
                    detail=_short(a.details),
                    direction=a.direction,
                    status=activity_status(a, today),
                    contact_id=a.contact_id,
                    contact_name=n["contact"].get(a.contact_id) if a.contact_id else None,
                    company_id=a.company_id,
                    company_name=n["company"].get(a.company_id) if a.company_id else None,
                    opportunity_id=a.opportunity_id,
                )
            )

    message_days: set[tuple[uuid.UUID, date, str]] = set()
    if "message" in f.sources or "history" in f.sources:
        q = (
            select(OutreachMessage, Outreach, Contact)
            .join(Outreach, Outreach.id == OutreachMessage.outreach_id)
            .join(Contact, Contact.id == Outreach.contact_id)
            .where(
                OutreachMessage.owner_id == owner_id,
                OutreachMessage.state.in_(("sent", "received")),
                OutreachMessage.occurred_at >= lo,
                OutreachMessage.occurred_at < hi,
            )
        )
        if f.contact_id:
            q = q.where(Outreach.contact_id == f.contact_id)
        if f.company_id:
            q = q.where(Contact.company_id == f.company_id)
        if f.opportunity_id:
            q = q.where(Outreach.opportunity_id == f.opportunity_id)
        for m, o, c in db.execute(q.limit(MAX_ROWS_PER_SOURCE)).all():
            if m.occurred_at is None:
                continue
            message_days.add((c.id, m.occurred_at.date(), m.direction))
            if "message" not in f.sources:
                continue
            sent = m.direction == "outbound"
            out.append(
                LogEntry(
                    at=m.occurred_at,
                    source="message",
                    record_id=o.id,
                    kind_label=f"{CHANNEL_LABELS.get(m.channel, m.channel)} {'sent' if sent else 'received'}",
                    title=f"{'To' if sent else 'From'} {c.full_name or 'someone'}: {PURPOSE_LABELS.get(o.purpose, o.purpose)}",
                    detail=_short(m.body),
                    direction=m.direction,
                    status=outreach_status(o, today),
                    contact_id=c.id,
                    contact_name=c.full_name,
                    company_id=c.company_id,
                    company_name=c.company_name,
                    opportunity_id=o.opportunity_id,
                )
            )

    if {"found", "applied"} & set(f.sources):
        q2 = select(Opportunity).where(
            Opportunity.owner_id == owner_id,
            or_(
                and_(Opportunity.applied_on >= f.since, Opportunity.applied_on <= f.until),
                and_(Opportunity.discovered_on >= f.since, Opportunity.discovered_on <= f.until),
            ),
        )
        if f.contact_id:
            q2 = q2.where(Opportunity.contact_id == f.contact_id)
        if f.company_id:
            q2 = q2.where(Opportunity.company_id == f.company_id)
        if f.opportunity_id:
            q2 = q2.where(Opportunity.id == f.opportunity_id)
        for opp in db.scalars(q2.limit(MAX_ROWS_PER_SOURCE)).all():
            base: dict[str, Any] = {
                "record_id": opp.id,
                "status": opportunity_status(opp, today),
                "contact_id": opp.contact_id,
                "company_id": opp.company_id,
                "company_name": opp.company_name,
                "opportunity_id": opp.id,
            }
            title = opp.title if not opp.company_name else f"{opp.title}, {opp.company_name}"
            if "applied" in f.sources and opp.applied_on and f.since <= opp.applied_on <= f.until:
                out.append(
                    LogEntry(
                        at=_start(opp.applied_on), source="applied", kind_label="Applied", title=title, **base
                    )
                )
            if (
                "found" in f.sources
                and opp.discovered_on
                and f.since <= opp.discovered_on <= f.until
                and opp.discovered_on != opp.applied_on
            ):
                out.append(
                    LogEntry(
                        at=_start(opp.discovered_on),
                        source="found",
                        kind_label=f"Found: {OPPORTUNITY_KIND_LABELS.get(opp.kind, opp.kind)}",
                        title=title,
                        **base,
                    )
                )

    if "stage" in f.sources:
        q3 = (
            select(InterviewStage, Opportunity)
            .join(Opportunity, Opportunity.id == InterviewStage.opportunity_id)
            .where(
                InterviewStage.owner_id == owner_id,
                InterviewStage.scheduled_at >= lo,
                InterviewStage.scheduled_at < hi,
            )
        )
        if f.contact_id:
            q3 = q3.where(Opportunity.contact_id == f.contact_id)
        if f.company_id:
            q3 = q3.where(Opportunity.company_id == f.company_id)
        if f.opportunity_id:
            q3 = q3.where(Opportunity.id == f.opportunity_id)
        for st, opp in db.execute(q3.limit(MAX_ROWS_PER_SOURCE)).all():
            if st.scheduled_at is None:
                continue
            out.append(
                LogEntry(
                    at=st.scheduled_at,
                    source="stage",
                    record_id=opp.id,
                    kind_label="Interview",
                    title=f"{st.name}: {opp.title}" + (f", {opp.company_name}" if opp.company_name else ""),
                    detail=_short(st.notes),
                    status=opportunity_status(opp, today),
                    contact_id=opp.contact_id,
                    company_id=opp.company_id,
                    company_name=opp.company_name,
                    opportunity_id=opp.id,
                )
            )

    if "saved" in f.sources:
        q4 = select(SavedItem).where(
            SavedItem.owner_id == owner_id,
            func.coalesce(SavedItem.saved_at, SavedItem.created_at) >= lo,
            func.coalesce(SavedItem.saved_at, SavedItem.created_at) < hi,
        )
        for col, value in (
            (SavedItem.contact_id, f.contact_id),
            (SavedItem.company_id, f.company_id),
            (SavedItem.opportunity_id, f.opportunity_id),
        ):
            if value is not None:
                q4 = q4.where(col == value)
        items = db.scalars(q4.limit(MAX_ROWS_PER_SOURCE)).all()
        n = names(db, owner_id, {i.contact_id for i in items}, {i.company_id for i in items}, set())
        for it in items:
            out.append(
                LogEntry(
                    at=it.saved_at or it.created_at,
                    source="saved",
                    record_id=it.id,
                    kind_label="Research saved" if it.kind == "research" else "Saved",
                    title=it.title or ("Saved LinkedIn post" if it.kind == "post" else "Saved item"),
                    detail=_short(it.notes or it.summary),
                    contact_id=it.contact_id,
                    contact_name=n["contact"].get(it.contact_id) if it.contact_id else None,
                    company_id=it.company_id,
                    company_name=n["company"].get(it.company_id) if it.company_id else None,
                    opportunity_id=it.opportunity_id,
                )
            )

    if "history" in f.sources:
        q5 = (
            select(ContactEvent, Contact)
            .join(Contact, Contact.id == ContactEvent.contact_id)
            .where(
                ContactEvent.owner_id == owner_id,
                ContactEvent.occurred_on >= f.since,
                ContactEvent.occurred_on <= f.until,
            )
        )
        if f.contact_id:
            q5 = q5.where(ContactEvent.contact_id == f.contact_id)
        if f.company_id:
            q5 = q5.where(Contact.company_id == f.company_id)
        if f.opportunity_id:
            q5 = q5.where(false())
        for ev, c in db.execute(q5.limit(MAX_ROWS_PER_SOURCE)).all():
            # Outreach messages are mirrored into the contact history; show each contact only once.
            if (c.id, ev.occurred_on, ev.direction) in message_days:
                continue
            sent = ev.direction == "outbound"
            out.append(
                LogEntry(
                    at=_start(ev.occurred_on),
                    source="history",
                    record_id=c.id,
                    kind_label=f"{CHANNEL_LABELS.get(ev.channel, ev.channel)} {'sent' if sent else 'received'}",
                    title=f"{'To' if sent else 'From'} {c.full_name or 'someone'}",
                    detail=_short(ev.summary),
                    direction=ev.direction,
                    contact_id=c.id,
                    contact_name=c.full_name,
                    company_id=c.company_id,
                    company_name=c.company_name,
                )
            )

    if f.q and f.q.strip():
        needle = f.q.strip().lower()
        out = [
            e
            for e in out
            if any(
                needle in (v or "").lower()
                for v in (e.title, e.detail, e.contact_name, e.company_name, e.kind_label)
            )
        ]
    missing: set[uuid.UUID | None] = {e.contact_id for e in out if e.contact_id and not e.contact_name}
    if missing:
        found = names(db, owner_id, missing, set(), set())["contact"]
        for e in out:
            if e.contact_id and not e.contact_name:
                e.contact_name = found.get(e.contact_id)
    out.sort(key=lambda e: (e.at, str(e.record_id)), reverse=True)
    return out[offset : offset + limit], len(out)


# --- Report: the questions people ask --------------------------------------------------------------------------

Period = Literal["today", "this_week", "last_7_days", "this_month", "last_30_days"]
PERIOD_LABELS: dict[str, str] = {
    "today": "today",
    "this_week": "this week",
    "last_7_days": "in the last 7 days",
    "this_month": "this month",
    "last_30_days": "in the last 30 days",
}


def period_range(period: str, today: date) -> tuple[date, date]:
    if period == "today":
        return today, today
    if period == "this_week":
        return today - timedelta(days=today.weekday()), today
    if period == "last_7_days":
        return today - timedelta(days=6), today
    if period == "this_month":
        return today.replace(day=1), today
    if period == "last_30_days":
        return today - timedelta(days=29), today
    raise UnprocessableError("activity.period", "Unknown period.")


@dataclass
class Contacted:
    contact_id: uuid.UUID | None
    name: str
    company: str | None
    channel: str
    at: datetime
    purpose: str | None
    outreach_id: uuid.UUID | None
    replied: bool


@dataclass
class Applied:
    opportunity_id: uuid.UUID
    title: str
    company: str | None
    applied_on: date | None
    status: str
    status_label: str


@dataclass
class Report:
    period: str
    period_label: str
    since: date
    until: date
    contacted: list[Contacted]
    replies: int
    applied_in_period: list[Applied]
    applied_all: list[Applied]
    waiting: list[WorkItem]
    overdue: list[WorkItem]
    completed: list[LogEntry]
    next_steps: list[WorkItem]


def report(db: Session, owner_id: uuid.UUID, today: date, period: str) -> Report:
    """Who you emailed or messaged, where you applied, where you're waiting, what's overdue, done and next.

    Deterministic, so it answers the same with or without an AI model; the assistant reads it through a tool.
    """
    since, until = period_range(period, today)
    lo, hi = _start(since), _start(until + timedelta(days=1))

    contacted: list[Contacted] = []
    replies = 0
    rows = db.execute(
        select(OutreachMessage, Outreach, Contact)
        .join(Outreach, Outreach.id == OutreachMessage.outreach_id)
        .join(Contact, Contact.id == Outreach.contact_id)
        .where(
            OutreachMessage.owner_id == owner_id,
            OutreachMessage.state.in_(("sent", "received")),
            OutreachMessage.occurred_at >= lo,
            OutreachMessage.occurred_at < hi,
        )
        .order_by(OutreachMessage.occurred_at.desc())
    ).all()
    replied_threads = {o.id for m, o, _ in rows if m.direction == "inbound"}
    replies = sum(1 for m, _, _ in rows if m.direction == "inbound")
    seen: set[tuple[uuid.UUID, str]] = set()
    for m, o, c in rows:
        if m.direction != "outbound" or m.occurred_at is None or (c.id, m.channel) in seen:
            continue
        seen.add((c.id, m.channel))
        contacted.append(
            Contacted(
                contact_id=c.id,
                name=c.full_name or "(no name)",
                company=c.company_name,
                channel=m.channel,
                at=m.occurred_at,
                purpose=PURPOSE_LABELS.get(o.purpose, o.purpose),
                outreach_id=o.id,
                replied=o.id in replied_threads
                or (o.last_response_at is not None and o.last_response_at >= m.occurred_at),
            )
        )
    for a in db.scalars(
        select(Activity).where(
            Activity.owner_id == owner_id,
            Activity.kind.in_(MESSAGE_KINDS),
            or_(Activity.direction.is_(None), Activity.direction == "outbound"),
            _when() >= lo,
            _when() < hi,
        )
    ).all():
        contacted.append(
            Contacted(
                contact_id=a.contact_id,
                name=a.with_name or a.title,
                company=None,
                channel="email" if a.kind == "email" else "linkedin",
                at=a.occurred_at or a.created_at,
                purpose=None,
                outreach_id=None,
                replied=False,
            )
        )
    contacted.sort(key=lambda x: x.at, reverse=True)

    def applied_row(o: Opportunity) -> Applied:
        return Applied(
            opportunity_id=o.id,
            title=o.title,
            company=o.company_name,
            applied_on=o.applied_on,
            status=opportunity_status(o, today),
            status_label=OPPORTUNITY_STATUS_LABELS.get(o.status, o.status),
        )

    applied = db.scalars(
        select(Opportunity)
        .where(Opportunity.owner_id == owner_id, Opportunity.status.in_(APPLIED_OR_LATER))
        .order_by(Opportunity.applied_on.desc().nulls_last(), Opportunity.created_at.desc())
    ).all()
    applied_all = [applied_row(o) for o in applied]
    applied_in_period = [a for a in applied_all if a.applied_on and since <= a.applied_on <= until]

    sections = work(db, owner_id, today)
    waiting = [i for s in sections.values() for i in s.items if i.status == "waiting"]
    overdue = sections["overdue"].items

    done, _ = activity_log(
        db,
        owner_id,
        today,
        LogFilters(since=since, until=until, sources=("activity", "applied", "stage")),
        0,
        200,
    )
    completed = [e for e in done if e.source != "activity" or e.status == "completed"]
    next_steps = (sections["overdue"].items + sections["today"].items + sections["upcoming"].items)[:10]
    if len(next_steps) < 10:
        next_steps += (sections["in_progress"].items + sections["planned"].items)[: 10 - len(next_steps)]
    return Report(
        period=period,
        period_label=PERIOD_LABELS.get(period, period),
        since=since,
        until=until,
        contacted=contacted,
        replies=replies,
        applied_in_period=applied_in_period,
        applied_all=applied_all,
        waiting=waiting,
        overdue=overdue,
        completed=completed,
        next_steps=next_steps,
    )

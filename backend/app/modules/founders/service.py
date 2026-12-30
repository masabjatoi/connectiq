"""Founder intelligence: who is listed, what is known about them, and what to do next.

What a contact already holds (name, title, company, place, messages) is read live from the contact, so this can never
disagree with the People page. Nothing here sends anything: an approach becomes an outreach draft, which you approve
and send yourself, and people who never answered you are never suggested again.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError, not_found
from app.core.pagination import PageParams, Sort, count
from app.db.base import uuid7
from app.modules.activity.models import Activity
from app.modules.assist.provider import get_provider
from app.modules.assist.search import get_search
from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog
from app.modules.connections.filters import escape_like
from app.modules.connections.normalize import normalize_profile_url
from app.modules.contacts.models import Company, Contact
from app.modules.founders import classify, messages, places, scoring
from app.modules.founders.models import (
    AUTOMATIC_STAGES,
    PIPELINE,
    TOPICS,
    Finding,
    Founder,
    FounderSettings,
    Idea,
    keys,
)
from app.modules.founders.schemas import (
    EngagementIn,
    EngagementOut,
    FindingIn,
    FindingOut,
    FounderDetail,
    FounderIn,
    FounderOut,
    FounderUpdate,
    HistoryItem,
    IdeaIn,
    IdeaOut,
    OutreachRef,
    Plan,
    PlanOut,
    ScorePart,
    SettingsIO,
    Weekly,
    WeeklyItem,
)
from app.modules.outreach import service as outreach
from app.modules.outreach.models import FINISHED, Outreach
from app.modules.people.models import Person

MAX_IDEAS = 3
MAX_WEEKLY, MAX_BUILD_HOURS, LIGHT_HOURS, RESEARCH_HOURS = 10, 8.0, 0.5, 0.5
STAGES = keys(PIPELINE)
TOPIC_LABELS = dict(TOPICS)
# What there is to know before deciding how to be useful.
CORE_TOPICS = ("company", "product", "customers", "problem", "momentum", "background")
NOT_NOW = ("nurture", "closed", "collaboration_active")

NAME = func.coalesce(Contact.full_name, Founder.name)
HEADLINE = func.coalesce(Contact.position, Founder.headline)
COMPANY = func.coalesce(Contact.company_name, Founder.company_name)
COUNTRY = case((Founder.contact_id.is_not(None), Contact.country), else_=Founder.country)
CITY = case((Founder.contact_id.is_not(None), Contact.city), else_=Founder.city)
INDUSTRY = func.coalesce(Founder.industry, Company.industry)
SEGMENT = places.segment_sql(COUNTRY, CITY)
# You wrote to them, or they wrote to you: on LinkedIn (imported chats) or through outreach.
REACHED = and_(
    Founder.contact_id.is_not(None),
    or_(
        Contact.messages_sent > 0,
        Contact.messages_received > 0,
        exists().where(Outreach.contact_id == Contact.id, Outreach.last_contacted_at.is_not(None)),
        exists().where(
            Person.contact_id == Contact.id,
            or_(
                Person.last_contacted_on.is_not(None),
                Person.status.in_(("contacted", "replied", "in_conversation", "not_interested")),
            ),
        ),
    ),
)


def _now() -> datetime:
    return datetime.now(UTC)


# --- Settings ------------------------------------------------------------------------------------------------------


def settings(db: Session, owner_id: uuid.UUID) -> SettingsIO:
    s = db.get(FounderSettings, owner_id)
    if s is None:
        return SettingsIO()
    return SettingsIO(offer=s.offer, hours_per_week=s.hours_per_week, avoid_companies=s.avoid_companies)


def save_settings(db: Session, owner_id: uuid.UUID, body: SettingsIO) -> SettingsIO:
    s = db.get(FounderSettings, owner_id)
    if s is None:
        s = FounderSettings(owner_id=owner_id)
        db.add(s)
    s.offer, s.hours_per_week = body.offer or None, body.hours_per_week
    s.avoid_companies = list(dict.fromkeys(body.avoid_companies))
    db.flush()
    sync(db, owner_id)  # the list decides who is left out
    return settings(db, owner_id)


# --- Finding founders among your connections -----------------------------------------------------------------------


@dataclass
class SyncResult:
    added: int = 0
    updated: int = 0
    linked: int = 0
    off_limits: int = 0


def _apply_avoid_list(f: Founder, avoid: list[str], *texts: str | None) -> None:
    if f.off_limits_source == "user":
        return
    hit = classify.avoided(avoid, *texts)
    f.off_limits_source = "list" if hit else None
    f.off_limits_reason = (
        f"Linked to {hit}, which is on your list of companies to leave out." if hit else None
    )


def sync(db: Session, owner_id: uuid.UUID) -> SyncResult:
    """List every connection whose title suggests a founder. Running it again changes only what really changed.

    Only judgements made from a title are ever revised: what research or you decided stays.
    """
    out = SyncResult()
    avoid = settings(db, owner_id).avoid_companies
    founders = list(db.scalars(select(Founder).where(Founder.owner_id == owner_id)))
    by_contact = {f.contact_id: f for f in founders if f.contact_id is not None}
    by_key = {f.profile_key: f for f in founders if f.contact_id is None and f.profile_key}
    for cid, position, company, key in db.execute(
        select(Contact.id, Contact.position, Contact.company_name, Contact.profile_key).where(
            Contact.owner_id == owner_id
        )
    ).tuples():
        verdict = classify.from_title(position)
        f = by_contact.get(cid)
        if f is None and key in by_key:  # someone you found earlier is now a connection
            f = by_key[key]
            f.contact_id = cid
            out.linked += 1
        if f is None:
            if verdict is None:
                continue
            f = Founder(
                id=uuid7(),
                owner_id=owner_id,
                contact_id=cid,
                origin="connection",
                profile_key=key,
                status=verdict.status,
                role=verdict.role,
                status_reason=verdict.reason,
            )
            db.add(f)
            founders.append(f)
            out.added += 1
        elif f.status_source == "title":
            new = (
                (verdict.status, verdict.role, verdict.reason)
                if verdict
                else ("not_founder", f.role, "Their title no longer says they founded or run a company.")
            )
            if (f.status, f.role, f.status_reason) != new:
                f.status, f.role, f.status_reason = new
                out.updated += 1
        _apply_avoid_list(f, avoid, position, company)
    for f in founders:
        if f.contact_id is None:
            _apply_avoid_list(f, avoid, f.headline, f.company_name)
    out.off_limits = sum(1 for f in founders if f.off_limits_reason)
    db.flush()
    rescore(db, owner_id)
    if out.added or out.updated or out.linked:
        audit.record(
            db,
            owner_id,
            "founders.synced",
            "founder",
            None,
            {"added": out.added, "updated": out.updated, "linked": out.linked},
            actor="system",
        )
    return out


# --- Reading -------------------------------------------------------------------------------------------------------


@dataclass
class Filters:
    q: str | None = None
    segment: str | None = None
    country: str | None = None
    city: str | None = None
    industry: str | None = None
    company_stage: str | None = None
    venture_type: str | None = None
    connected: bool | None = None
    reached: bool | None = None
    status: str | None = None
    role: str | None = None
    idea_kind: str | None = None
    tier: int | None = None
    research_status: str | None = None
    stage: str | None = None
    contact_id: uuid.UUID | None = None
    include_off_limits: bool = False


SORTS = {
    "score": Founder.score,
    "relationship": Founder.relationship_score,
    "name": func.lower(NAME),
    "company": func.lower(COMPANY),
    "connected_on": Contact.connected_on,
    "researched_at": Founder.researched_at,
    "next_action_on": Founder.next_action_on,
}


def _base(owner_id: uuid.UUID) -> Any:
    return (
        select(Founder, Contact, Company, SEGMENT, REACHED)
        .select_from(Founder)
        .outerjoin(Contact, Contact.id == Founder.contact_id)
        .outerjoin(Company, Company.id == Contact.company_id)
        .where(Founder.owner_id == owner_id)
    )


def _where(f: Filters) -> list[Any]:
    out: list[Any] = []
    if f.q and f.q.strip():
        like = f"%{escape_like(f.q.strip().lower())}%"
        text = func.lower(func.concat_ws(" ", NAME, HEADLINE, COMPANY, INDUSTRY, CITY, COUNTRY))
        out.append(text.like(like, escape="\\"))
    for value, column in (
        (f.segment, SEGMENT),
        (f.company_stage, Founder.company_stage),
        (f.venture_type, Founder.venture_type),
        (f.role, Founder.role),
        (f.tier, Founder.tier),
        (f.research_status, Founder.research_status),
        (f.stage, Founder.stage),
        (f.contact_id, Founder.contact_id),
    ):
        if value is not None:
            out.append(column == value)
    for text_value, column in ((f.city, CITY), (f.country, COUNTRY), (f.industry, INDUSTRY)):
        if text_value:
            out.append(func.lower(column) == text_value.strip().lower())
    if f.status:
        out.append(Founder.status == f.status)
    elif f.contact_id is None:
        out.append(Founder.status != "not_founder")
    if f.connected is not None:
        out.append(Founder.contact_id.is_not(None) if f.connected else Founder.contact_id.is_(None))
    if f.reached is not None:
        out.append(REACHED if f.reached else ~REACHED)
    if f.idea_kind:
        out.append(
            exists().where(Idea.founder_id == Founder.id, Idea.kind == f.idea_kind, Idea.status != "dropped")
        )
    if not f.include_off_limits and f.contact_id is None:
        out.append(Founder.off_limits_reason.is_(None))
    return out


def list_founders(
    db: Session, owner_id: uuid.UUID, f: Filters, sort: Sort, pg: PageParams
) -> tuple[list[FounderOut], int]:
    stmt = _base(owner_id).where(*_where(f))
    total = count(db, stmt.with_only_columns(Founder.id))
    default = [Founder.score.desc(), func.lower(NAME)]
    rows = db.execute(
        stmt.order_by(*sort.clauses(SORTS, default, Founder.id)).limit(pg.page_size).offset(pg.offset)
    ).all()
    return _build(db, owner_id, rows), total


def get(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, *, lock: bool = False) -> Founder:
    stmt = select(Founder).where(Founder.id == founder_id, Founder.owner_id == owner_id)
    f = db.scalars(stmt.with_for_update() if lock else stmt).first()
    if f is None:
        raise not_found()
    return f


def findings(db: Session, founder_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[Finding]]:
    out: dict[uuid.UUID, list[Finding]] = defaultdict(list)
    order = {k: i for i, k in enumerate(keys(TOPICS))}
    rows = db.scalars(
        select(Finding)
        .where(Finding.founder_id.in_(founder_ids), Finding.superseded_at.is_(None))
        .order_by(Finding.created_at, Finding.id)
    )
    for r in rows:
        out[r.founder_id].append(r)
    for items in out.values():
        items.sort(key=lambda x: (order[x.topic], x.kind != "fact"))
    return out


def ideas(db: Session, founder_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[Idea]]:
    out: dict[uuid.UUID, list[Idea]] = defaultdict(list)
    for r in db.scalars(
        select(Idea).where(Idea.founder_id.in_(founder_ids)).order_by(Idea.created_at, Idea.id)
    ):
        out[r.founder_id].append(r)
    for items in out.values():
        items.sort(key=lambda x: (x.status == "dropped", -(x.value_fit + x.skill_fit)))
    return out


@dataclass(frozen=True)
class Reach:
    key: str  # not_connected | blocked | waiting | your_turn | talked | open
    note: str


def _reaches(db: Session, owner_id: uuid.UUID, contacts: Iterable[Contact | None]) -> dict[uuid.UUID, Reach]:
    """Where you stand with each contact, and so whether writing to them is an option at all."""
    people = {c.id: c for c in contacts if c is not None}
    if not people:
        return {}
    threads: dict[uuid.UUID, list[Outreach]] = defaultdict(list)
    for o in db.scalars(
        select(Outreach).where(Outreach.owner_id == owner_id, Outreach.contact_id.in_(people))
    ):
        threads[o.contact_id].append(o)
    marked = dict(
        db.execute(
            select(Person.contact_id, Person.status).where(
                Person.owner_id == owner_id, Person.contact_id.in_(people)
            )
        )
        .tuples()
        .all()
    )
    out: dict[uuid.UUID, Reach] = {}
    for cid, c in people.items():
        mine = threads[cid]
        if marked.get(cid) == "do_not_contact" or any(o.status == "do_not_contact" for o in mine):
            out[cid] = Reach("blocked", "You marked them as not to be contacted.")
            continue
        wrote = [d for d in [*(o.last_contacted_at for o in mine)] if d is not None]
        heard = [d for d in [c.last_reply_at, *(o.last_response_at for o in mine)] if d is not None]
        if (
            c.messages_sent
            and c.last_message_at
            and (c.last_reply_at is None or c.last_message_at > c.last_reply_at)
        ):
            wrote.append(c.last_message_at)
        if wrote and (not heard or max(wrote) > max(heard)):
            out[cid] = Reach("waiting", "You wrote last and they haven't answered. Don't write again.")
        elif heard:
            out[cid] = Reach("your_turn", "They wrote last. It's your turn to answer.")
        elif wrote or marked.get(cid) in ("contacted", "replied", "in_conversation", "not_interested"):
            out[cid] = Reach("talked", "You marked them as already contacted.")
        else:
            out[cid] = Reach("open", "Connected, and you have never written to them.")
    return out


NOT_CONNECTED = Reach("not_connected", "Not in your network yet: start in public or with an invitation note.")


def _build(db: Session, owner_id: uuid.UUID, rows: Sequence[Any]) -> list[FounderOut]:
    ids = [r[0].id for r in rows]
    known, plans = findings(db, ids), ideas(db, ids)
    reaches = _reaches(db, owner_id, [r[1] for r in rows])
    out = []
    for f, c, co, segment, reached in rows:
        reach = reaches[c.id] if c is not None else NOT_CONNECTED
        about = next((x.statement for x in known[f.id] if x.topic == "company"), None) or next(
            (x.statement for x in known[f.id] if x.topic == "product"), None
        )
        best = next((i.title for i in plans[f.id] if i.status != "dropped"), None)
        out.append(
            FounderOut(
                id=f.id,
                contact_id=f.contact_id,
                company_id=co.id if co else None,
                connected=c is not None,
                name=(c.full_name if c else None) or f.name or "Unnamed",
                headline=(c.position if c else None) or f.headline,
                company_name=(c.company_name if c else None) or f.company_name,
                profile_url=(c.profile_url if c else None) or f.profile_url,
                country=c.country if c else f.country,
                city=c.city if c else f.city,
                segment=segment,
                connected_on=c.connected_on if c else None,
                status=f.status,
                status_reason=f.status_reason,
                role=f.role,
                website=f.website,
                industry=f.industry or (co.industry if co else None),
                industry_checked=f.industry is not None
                or bool(co and co.industry and co.field_status.get("industry") != "inferred"),
                venture_type=f.venture_type,
                company_stage=f.company_stage,
                business_model=f.business_model,
                research_status=f.research_status,
                researched_at=f.researched_at,
                stage=f.stage,
                off_limits_reason=f.off_limits_reason,
                next_action=f.next_action,
                next_action_on=f.next_action_on,
                score=f.score,
                opportunity_score=f.opportunity_score,
                relationship_score=f.relationship_score,
                tier=f.tier,
                reached=bool(reached),
                reach=reach.key,
                reach_note=reach.note,
                summary=about,
                best_idea=best,
            )
        )
    return out


def _missing(known: Sequence[Finding]) -> list[str]:
    have = {x.topic for x in known if _sourced(x)}
    return [TOPIC_LABELS[t] for t in CORE_TOPICS if t not in have]


def plan_out(raw: dict[str, Any]) -> PlanOut:
    p = PlanOut.model_validate(raw or {})
    p.note_problems = messages.problems(p.connection_note, limit=messages.MAX_NOTE)
    p.message_problems = messages.problems(p.first_message, limit=messages.MAX_MESSAGE)
    return p


_ACTIONS = {
    "founder.added": "Added",
    "founder.updated": "Details changed",
    "founder.stage": "Moved to",
    "founder.finding_added": "Finding added",
    "founder.finding_removed": "Finding removed",
    "founder.idea_saved": "Idea saved",
    "founder.idea_removed": "Idea removed",
    "founder.plan_saved": "Approach saved",
    "founder.draft_created": "Message draft prepared for review",
    "founder.engaged": "Engagement logged",
    "founder.researched": "Researched",
    "founder.ideas_suggested": "Ideas suggested",
    "founders.synced": "Looked for founders among your connections",
    "founders.discovered": "Searched for new startups",
}
_WHO = {"user": "You", "system": "ConnectIQ", "agent": "Research agent", "assistant": "Assistant"}


def _describe(a: AuditLog) -> HistoryItem:
    what = _ACTIONS.get(a.action, "Changed")
    ch = a.changes or {}
    if a.action == "founder.stage":
        what = f"Moved to {dict(PIPELINE).get(str(ch.get('stage')), 'another stage')}"
    elif a.action == "founder.researched":
        n = int(ch.get("findings", 0))
        what = f"Researched: {n} finding{'' if n == 1 else 's'}" + (
            ", not enough evidence" if ch.get("status") == "insufficient" else ""
        )
    elif a.action == "founders.synced":
        what = f"{what}: {ch.get('added', 0)} added, {ch.get('updated', 0)} updated"
    elif a.action == "founders.discovered":
        n = int(ch.get("added", 0))
        what = f"{what}: {n} founder{'' if n == 1 else 's'} added"
    elif ch.get("title"):
        what = f"{what}: {ch['title']}"
    return HistoryItem(at=a.created_at, what=what, who=_WHO.get(a.actor, "ConnectIQ"))


def detail(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID) -> FounderDetail:
    row = db.execute(_base(owner_id).where(Founder.id == founder_id)).first()
    if row is None:
        raise not_found()
    f: Founder = row[0]
    known = findings(db, [f.id])[f.id]
    threads = (
        db.scalars(
            select(Outreach)
            .where(Outreach.owner_id == owner_id, Outreach.contact_id == f.contact_id)
            .order_by(Outreach.updated_at.desc())
        ).all()
        if f.contact_id
        else []
    )
    done = db.scalars(
        select(Activity)
        .where(Activity.owner_id == owner_id, Activity.founder_id == f.id)
        .order_by(Activity.occurred_at.desc(), Activity.id.desc())
    )
    return FounderDetail(
        **_build(db, owner_id, [row])[0].model_dump(),
        notes=f.notes,
        findings=[FindingOut.model_validate(x) for x in known],
        ideas=[IdeaOut.model_validate(x) for x in ideas(db, [f.id])[f.id]],
        plan=plan_out(f.plan),
        score_detail=[ScorePart(**d) for d in f.score_detail],
        missing_topics=_missing(known),
        engagements=[
            EngagementOut(
                id=a.id, what=a.title, details=a.details, on=a.occurred_at.date() if a.occurred_at else None
            )
            for a in done
        ],
        outreach=[OutreachRef.model_validate(o, from_attributes=True) for o in threads],
        history=[_describe(a) for a in audit.for_entity(db, owner_id, "founder", f.id, 50)],
    )


def distinct_values(db: Session, owner_id: uuid.UUID) -> tuple[list[str], list[str], list[str]]:
    """Countries, cities and industries that occur, for the filters."""
    listed = [Founder.owner_id == owner_id, Founder.status != "not_founder"]

    def values(column: Any) -> list[str]:
        stmt = (
            select(column)
            .select_from(Founder)
            .outerjoin(Contact, Contact.id == Founder.contact_id)
            .outerjoin(Company, Company.id == Contact.company_id)
            .where(*listed, column.is_not(None))
            .distinct()
        )
        return sorted(str(v) for v in db.scalars(stmt))

    return values(COUNTRY), values(CITY), values(INDUSTRY)


def summary(db: Session, owner_id: uuid.UUID, today: date) -> dict[str, Any]:
    """The dashboard's numbers. They count the same people the directory shows, so each one opens a matching list."""
    has_idea = exists().where(Idea.founder_id == Founder.id, Idea.status != "dropped")
    ready = exists().where(Idea.founder_id == Founder.id, Idea.status == "ready")
    rows = db.execute(
        _base(owner_id)
        .with_only_columns(
            Founder.status,
            Founder.venture_type,
            Founder.contact_id,
            SEGMENT,
            REACHED,
            Founder.research_status,
            Founder.stage,
            Founder.tier,
            Founder.next_action_on,
            has_idea,
            ready,
            func.lower(COMPANY),
        )
        .where(*_where(Filters()))
    ).all()
    out: dict[str, Any] = dict.fromkeys(
        [
            "total",
            "confirmed",
            "claimed",
            "potential",
            "startups",
            "pakistan",
            "england",
            "connections",
            "discoveries",
            "not_reached",
            "with_opportunity",
            "ideas_ready",
            "insufficient",
            "due",
        ],
        0,
    )
    stages: dict[str, int] = dict.fromkeys(STAGES, 0)
    segments: dict[str, int] = {k: 0 for k, _ in places.SEGMENTS}
    tiers: dict[str, int] = {"1": 0, "2": 0, "3": 0, "4": 0}
    companies: set[str] = set()
    for (
        status,
        venture,
        cid,
        segment,
        reached,
        research,
        stage,
        tier,
        due_on,
        idea,
        is_ready,
        company,
    ) in rows:
        out["total"] += 1
        out[status] += 1
        out["startups"] += venture == "startup"
        out["pakistan"] += segment == "pakistan"
        out["england"] += segment == "england"
        out["connections"] += cid is not None
        out["discoveries"] += cid is None
        out["not_reached"] += not reached
        out["with_opportunity"] += bool(idea)
        out["ideas_ready"] += bool(is_ready)
        out["insufficient"] += research == "insufficient"
        out["due"] += due_on is not None and due_on <= today
        stages[stage] += 1
        segments[segment] += 1
        if tier:
            tiers[str(tier)] += 1
        if research == "done" and company:
            companies.add(company)
    return {
        **out,
        "companies_researched": len(companies),
        "by_stage": stages,
        "by_segment": segments,
        "by_tier": tiers,
        "ai_ready": get_provider() is not None,
        "web_ready": get_search() is not None,
    }


def activity(
    db: Session, owner_id: uuid.UUID, limit: int = 60
) -> list[tuple[HistoryItem, uuid.UUID | None, str | None]]:
    rows = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.owner_id == owner_id, AuditLog.entity_type == "founder")
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
        )
    )
    names = dict(
        db.execute(
            _base(owner_id)
            .with_only_columns(Founder.id, NAME)
            .where(Founder.id.in_([a.entity_id for a in rows if a.entity_id]))
        )
        .tuples()
        .all()
    )
    return [
        (_describe(a), a.entity_id if a.entity_id in names else None, names.get(a.entity_id)) for a in rows
    ]


# --- Scoring -------------------------------------------------------------------------------------------------------


def _sourced(x: Finding) -> bool:
    return x.kind == "fact"


def rescore(db: Session, owner_id: uuid.UUID, founder_ids: Sequence[uuid.UUID] | None = None) -> None:
    db.flush()
    stmt = _base(owner_id)
    if founder_ids is not None:
        stmt = stmt.where(Founder.id.in_(founder_ids))
    rows = db.execute(stmt).all()
    ids = [r[0].id for r in rows]
    known, plans = findings(db, ids), ideas(db, ids)
    threads: dict[uuid.UUID, list[Outreach]] = defaultdict(list)
    for o in db.scalars(
        select(Outreach).where(
            Outreach.owner_id == owner_id,
            Outreach.contact_id.in_([r[1].id for r in rows if r[1] is not None]),
        )
    ):
        threads[o.contact_id].append(o)
    today = _now().date()
    for f, c, _, segment, _ in rows:
        rel = scoring.Relationship()
        if c is not None:
            mine = threads[c.id]
            replies = [d for d in [c.last_reply_at, *(o.last_response_at for o in mine)] if d is not None]
            rel = scoring.Relationship(
                connected=True,
                sent=c.messages_sent + sum(o.last_contacted_at is not None for o in mine),
                received=c.messages_received + sum(o.last_response_at is not None for o in mine),
                last_reply=max(replies).date() if replies else None,
                interested=any(o.response == "positive" for o in mine),
            )
        s = scoring.score(
            scoring.Inputs(
                segment=segment,
                research_status=f.research_status,
                startup=f.venture_type == "startup",
                findings=[
                    scoring.FindingIn(str(x.id), x.topic, _sourced(x), x.happened_on) for x in known[f.id]
                ],
                ideas=[
                    scoring.IdeaIn(
                        i.kind,
                        i.value_fit,
                        i.skill_fit,
                        tuple(i.finding_ids),
                        bool(i.founder_gain and i.my_gain),
                        i.effort_hours,
                    )
                    for i in plans[f.id]
                    if i.status != "dropped"
                ],
                relationship=rel,
            ),
            today,
        )
        f.score, f.opportunity_score, f.relationship_score = s.total, s.opportunity, s.relationship
        f.tier, f.score_detail = s.tier, s.detail
    db.flush()


def contact_changed(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID) -> None:
    """A message was sent, received or logged: the relationship part of the score follows."""
    fid = db.scalar(select(Founder.id).where(Founder.owner_id == owner_id, Founder.contact_id == contact_id))
    if fid is not None:
        rescore(db, owner_id, [fid])


# --- Writing -------------------------------------------------------------------------------------------------------


def _touch(
    db: Session, f: Founder, action: str, changes: dict[str, Any] | None = None, *, actor: str = "user"
) -> None:
    audit.record(db, f.owner_id, action, "founder", f.id, changes, actor=actor)


def _key(url: str | None) -> str | None:
    p = normalize_profile_url(url)
    return p.key if p else None


def _same(a: str | None, b: str | None) -> bool:
    return " ".join((a or "").split()).casefold() == " ".join((b or "").split()).casefold()


def find_existing(
    db: Session, owner_id: uuid.UUID, name: str, company: str | None, profile_url: str | None
) -> tuple[Founder | None, Contact | None]:
    """The founder record or contact that is already this person: by profile address, else by name and company."""
    key = _key(profile_url)
    if key:
        f = db.scalars(
            select(Founder).where(Founder.owner_id == owner_id, Founder.profile_key == key)
        ).first()
        c = db.scalars(
            select(Contact).where(Contact.owner_id == owner_id, Contact.profile_key == key)
        ).first()
        if f or c:
            return f, c
    folded = " ".join(name.split()).lower()
    for f, c, _, _, _ in db.execute(_base(owner_id).where(func.lower(NAME) == folded)):
        if _same((c.company_name if c else None) or f.company_name, company):
            return f, c
    for c in db.scalars(
        select(Contact).where(Contact.owner_id == owner_id, func.lower(Contact.full_name) == folded)
    ):
        if company and _same(c.company_name, company):
            return None, c
    return None, None


def add(db: Session, owner_id: uuid.UUID, body: FounderIn, *, actor: str = "user") -> Founder:
    contact: Contact | None = None
    if body.contact_id is not None:
        contact = db.scalars(
            select(Contact).where(Contact.id == body.contact_id, Contact.owner_id == owner_id)
        ).first()
        if contact is None:
            raise not_found()
        existing = db.scalars(
            select(Founder).where(Founder.owner_id == owner_id, Founder.contact_id == contact.id)
        ).first()
    else:
        existing, contact = find_existing(db, owner_id, body.name or "", body.company_name, body.profile_url)
        if existing is None and contact is not None:
            raise ConflictError(
                "founders.is_contact",
                "You're already connected to this person. Add them from their page instead.",
                details={"contact_id": str(contact.id)},
            )
    if existing is not None:
        raise ConflictError(
            "founders.duplicate", "This person is already listed.", details={"founder_id": str(existing.id)}
        )
    f = Founder(id=uuid7(), owner_id=owner_id, role=body.role, website=body.website, industry=body.industry)
    f.venture_type = body.venture_type
    if contact is not None:
        verdict = classify.from_title(contact.position)
        f.contact_id, f.origin, f.profile_key = contact.id, "connection", contact.profile_key
        f.status = verdict.status if verdict else "not_founder"
        f.role = verdict.role if verdict else body.role
        f.status_reason = verdict.reason if verdict else "You added them for research."
        f.status_source = "title" if verdict else "user"
        texts = (contact.position, contact.company_name)
    else:
        f.origin, f.name, f.headline, f.company_name = (
            "discovery",
            body.name,
            body.headline,
            body.company_name,
        )
        f.profile_url, f.profile_key = body.profile_url, _key(body.profile_url)
        f.country, f.city = body.country, body.city
        f.status, f.status_source = "claimed", "user"
        f.status_reason = "Not checked against a public source yet."
        texts = (body.headline, body.company_name)
    _apply_avoid_list(f, settings(db, owner_id).avoid_companies, *texts)
    db.add(f)
    db.flush()
    _touch(db, f, "founder.added", actor=actor)
    rescore(db, owner_id, [f.id])
    return f


IDENTITY = ("name", "headline", "company_name", "profile_url", "country", "city")


def update(
    db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, body: FounderUpdate, *, actor: str = "user"
) -> Founder:
    f = get(db, owner_id, founder_id, lock=True)
    data = body.model_dump(exclude_unset=True)
    if f.contact_id is not None and any(k in data for k in IDENTITY):
        raise UnprocessableError(
            "founders.edit_contact",
            "Name, title, company and place come from your contact: change them there.",
        )
    if "name" in data and not data["name"]:
        raise UnprocessableError("founders.no_name", "The name can't be empty.")
    if "profile_url" in data:
        key = _key(data["profile_url"])
        taken = key and db.scalar(
            select(Founder.id).where(
                Founder.owner_id == owner_id, Founder.profile_key == key, Founder.id != f.id
            )
        )
        if taken:
            raise ConflictError("founders.duplicate", "Another founder already has this profile address.")
        f.profile_key = key
    stage = data.pop("stage", None)
    if "status" in data and data["status"] is not None:
        f.status, f.status_source = data.pop("status"), "research" if actor != "user" else "user"
        f.status_reason = data.pop("status_reason", None) or "You decided this."
    if "off_limits_reason" in data:
        f.off_limits_reason = data.pop("off_limits_reason") or None
        f.off_limits_source = "user" if f.off_limits_reason else None
        if f.off_limits_reason is None:  # your list still applies
            c = db.get(Contact, f.contact_id) if f.contact_id else None
            texts = (c.position, c.company_name) if c else (f.headline, f.company_name)
            _apply_avoid_list(f, settings(db, owner_id).avoid_companies, *texts)
    for k, v in data.items():
        if k in ("status", "role") and v is None:
            continue
        setattr(f, k, v)
    if stage is not None:
        move(db, f, stage, actor=actor)
    if data or body.model_fields_set - {"stage"}:
        _touch(db, f, "founder.updated", {"fields": sorted(body.model_fields_set - {"stage"})}, actor=actor)
    rescore(db, owner_id, [f.id])
    return f


def move(db: Session, f: Founder, stage: str, *, actor: str = "user") -> None:
    if stage == f.stage:
        return
    f.stage, f.stage_changed_at = stage, _now()
    _touch(db, f, "founder.stage", {"stage": stage}, actor=actor)


def advance(db: Session, f: Founder, stage: str, *, actor: str) -> None:
    """Move forward by itself, only among the research stages. Never backwards, and never past your decisions."""
    if f.stage in AUTOMATIC_STAGES and STAGES.index(stage) > STAGES.index(f.stage):
        move(db, f, stage, actor=actor)


def delete(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID) -> None:
    f = get(db, owner_id, founder_id, lock=True)
    if f.contact_id is not None:
        raise ConflictError(
            "founders.is_contact", "This is one of your connections. Mark them as not a founder instead."
        )
    db.delete(f)


def add_finding(
    db: Session, f: Founder, body: FindingIn, *, actor: str = "user", accessed_on: date | None = None
) -> Finding:
    """Add one finding. The same statement from the same page is kept once."""
    held = db.scalars(
        select(Finding).where(
            Finding.founder_id == f.id, Finding.topic == body.topic, Finding.superseded_at.is_(None)
        )
    )
    for x in held:
        if _same(x.statement, body.statement) and x.source_url == body.source_url:
            return x
    x = Finding(
        id=uuid7(),
        owner_id=f.owner_id,
        founder_id=f.id,
        actor=actor,
        accessed_on=accessed_on or _now().date(),
        **body.model_dump(),
    )
    db.add(x)
    db.flush()
    return x


def _finding(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, finding_id: uuid.UUID) -> Finding:
    x = db.scalars(
        select(Finding).where(
            Finding.id == finding_id,
            Finding.owner_id == owner_id,
            Finding.founder_id == founder_id,
            Finding.superseded_at.is_(None),
        )
    ).first()
    if x is None:
        raise not_found()
    return x


def research_changed(db: Session, f: Founder, *, actor: str) -> None:
    """Your own findings count as research once there are enough sourced ones to act on."""
    known = findings(db, [f.id])[f.id]
    if enough(known):
        f.research_status, f.researched_at = "done", _now()
        advance(db, f, "research_completed", actor=actor)
    elif f.research_status == "done":
        f.research_status = "insufficient"


def enough(known: Sequence[Finding]) -> bool:
    """Enough to act on: at least three sourced findings, one of them saying what the company or product is."""
    topics = [x.topic for x in known if _sourced(x)]
    return len(topics) >= 3 and any(t in ("company", "product") for t in topics)


def save_finding(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, body: FindingIn) -> Finding:
    f = get(db, owner_id, founder_id, lock=True)
    x = add_finding(db, f, body)
    _touch(db, f, "founder.finding_added", {"title": TOPIC_LABELS[x.topic]})
    research_changed(db, f, actor="user")
    rescore(db, owner_id, [f.id])
    return x


def replace_finding(
    db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, finding_id: uuid.UUID, body: FindingIn
) -> Finding:
    """A correction is a new finding; the old one stays in the history, and ideas now rest on the new one."""
    f = get(db, owner_id, founder_id, lock=True)
    old = _finding(db, owner_id, founder_id, finding_id)
    old.superseded_at = _now()
    db.flush()
    x = add_finding(db, f, body)
    for i in ideas(db, [f.id])[f.id]:
        if str(old.id) in i.finding_ids:
            i.finding_ids = [str(x.id) if v == str(old.id) else v for v in i.finding_ids]
    _touch(db, f, "founder.updated", {"title": f"{TOPIC_LABELS[x.topic]} corrected"})
    research_changed(db, f, actor="user")
    rescore(db, owner_id, [f.id])
    return x


def remove_finding(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, finding_id: uuid.UUID) -> None:
    f = get(db, owner_id, founder_id, lock=True)
    x = _finding(db, owner_id, founder_id, finding_id)
    x.superseded_at = _now()
    db.flush()
    _touch(db, f, "founder.finding_removed", {"title": TOPIC_LABELS[x.topic]})
    research_changed(db, f, actor="user")
    rescore(db, owner_id, [f.id])


def save_idea(
    db: Session,
    owner_id: uuid.UUID,
    founder_id: uuid.UUID,
    body: IdeaIn,
    idea_id: uuid.UUID | None = None,
    *,
    actor: str = "user",
) -> Idea:
    f = get(db, owner_id, founder_id, lock=True)
    mine = ideas(db, [f.id])[f.id]
    i = next((x for x in mine if x.id == idea_id), None)
    if idea_id is not None and i is None:
        raise not_found()
    adding = (i is None or i.status == "dropped") and body.status != "dropped"
    if adding and sum(x.status != "dropped" for x in mine) >= MAX_IDEAS:
        raise ConflictError(
            "founders.too_many_ideas", f"Keep the best {MAX_IDEAS} ideas: drop one before adding another."
        )
    valid = {str(x.id) for x in findings(db, [f.id])[f.id]}
    data = body.model_dump()
    data["finding_ids"] = [str(v) for v in dict.fromkeys(body.finding_ids) if str(v) in valid]
    if i is None:
        i = Idea(id=uuid7(), owner_id=owner_id, founder_id=f.id, actor=actor)
        db.add(i)
    for k, v in data.items():
        setattr(i, k, v)
    i.actor = actor
    db.flush()
    _touch(db, f, "founder.idea_saved", {"title": i.title}, actor=actor)
    if i.status != "dropped":
        advance(db, f, "opportunity_identified", actor=actor)
    rescore(db, owner_id, [f.id])
    return i


def remove_idea(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, idea_id: uuid.UUID) -> None:
    f = get(db, owner_id, founder_id, lock=True)
    i = next((x for x in ideas(db, [f.id])[f.id] if x.id == idea_id), None)
    if i is None:
        raise not_found()
    _touch(db, f, "founder.idea_removed", {"title": i.title})
    db.delete(i)
    rescore(db, owner_id, [f.id])


def save_plan(
    db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, body: Plan, *, actor: str = "user"
) -> PlanOut:
    f = get(db, owner_id, founder_id, lock=True)
    f.plan = {**body.model_dump(), "actor": actor, "updated_at": _now().isoformat()}
    _touch(db, f, "founder.plan_saved", actor=actor)
    db.flush()
    return plan_out(f.plan)


def make_draft(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, today: date) -> uuid.UUID:
    """Turn the first message into an outreach draft. You still approve it and send it yourself."""
    f = get(db, owner_id, founder_id, lock=True)
    if f.off_limits_reason:
        raise ConflictError("founders.off_limits", f.off_limits_reason)
    if f.contact_id is None:
        raise ConflictError(
            "founders.not_connected",
            "You aren't connected yet, so there is nobody to message. Use the note instead.",
        )
    plan = plan_out(f.plan)
    if not plan.first_message:
        raise UnprocessableError("founders.no_message", "Write the first message before preparing a draft.")
    contact = db.get(Contact, f.contact_id)
    reach = _reaches(db, owner_id, [contact])[f.contact_id]
    if reach.key in ("waiting", "blocked"):
        raise ConflictError("founders.no_writing", reach.note)
    o = db.scalars(
        select(Outreach).where(
            Outreach.owner_id == owner_id,
            Outreach.contact_id == f.contact_id,
            Outreach.purpose == "collaboration",
            Outreach.status.not_in(FINISHED),
        )
    ).first()
    if o is not None and any(m.state in ("draft", "approved") for m in outreach.messages(db, o.id)):
        raise ConflictError(
            "founders.draft_exists",
            "There is already a draft for them, waiting for your review.",
            details={"outreach_id": str(o.id)},
        )
    if o is None:
        o = outreach.create(
            db,
            owner_id,
            f.contact_id,
            purpose="collaboration",
            channel="linkedin",
            objective_key=None,
            notes=plan.reason,
            with_draft=False,
            today=today,
        )
    outreach.add_draft(db, owner_id, o.id, plan.first_message, None, today)
    _touch(db, f, "founder.draft_created")
    if STAGES.index(f.stage) < STAGES.index("ready_for_engagement"):
        move(db, f, "ready_for_engagement")
    return o.id


def log_engagement(db: Session, owner_id: uuid.UUID, founder_id: uuid.UUID, body: EngagementIn) -> Activity:
    """Something you did in public or offline (a comment, an introduction). Shows in History too."""
    if body.on > _now().date() + timedelta(days=1):
        raise UnprocessableError("founders.future", "This can't have happened in the future.")
    f = get(db, owner_id, founder_id, lock=True)
    contact = db.get(Contact, f.contact_id) if f.contact_id else None
    a = Activity(
        id=uuid7(),
        owner_id=owner_id,
        founder_id=f.id,
        kind="networking",
        title=body.what,
        details=body.details,
        status="completed",
        occurred_at=datetime(body.on.year, body.on.month, body.on.day, 12, tzinfo=UTC),
        completed_at=_now(),
        contact_id=f.contact_id,
        with_name=None if contact else f.name,
    )
    db.add(a)
    _touch(db, f, "founder.engaged", {"title": body.what})
    db.flush()
    return a


# --- The week ------------------------------------------------------------------------------------------------------

_BY_STAGE = {
    "contribution_prepared": "Read your contribution once more, then prepare the message.",
    "ready_for_engagement": "Review the draft and send it yourself when you're happy with it.",
    "collaboration_proposed": "Check whether they need anything to decide.",
}


def _first_action(o: FounderOut, plan: PlanOut, idea: Idea | None) -> tuple[str, float]:
    """The next step and the hours that step takes, which is rarely the whole idea.

    Building comes first only once you've started on it, or when there is no lighter way to begin.
    """
    if o.stage in _BY_STAGE:
        return _BY_STAGE[o.stage], LIGHT_HOURS
    build = None
    if idea is not None and idea.status in ("idea", "preparing") and idea.experiment:
        # A week's share of something bigger.
        share = min(MAX_BUILD_HOURS, max(1.0, float(idea.effort_hours or 2)))
        build = f"Build the small experiment: {idea.experiment}", share
    if build and idea is not None and idea.status == "preparing":
        return build
    light = None
    if o.reach == "not_connected":
        if plan.public_engagement:
            light = plan.public_engagement
        elif plan.connection_note:
            light = "Send an invitation with your note."
    elif plan.strategy == "public_first" and plan.public_engagement:
        light = plan.public_engagement
    elif plan.first_message:
        light = "Review the first message, then prepare it as a draft."
    if light:
        return light, LIGHT_HOURS
    if build:
        return build
    if o.reach == "not_connected":
        return "Write a short invitation note.", LIGHT_HOURS
    return "Write the first message.", LIGHT_HOURS


def weekly(db: Session, owner_id: uuid.UUID, today: date, hours: int | None = None) -> Weekly:
    """Five to ten people for this week, fitted into the hours you have.

    First anyone who is waiting for you or whose date has come, then the best researched people you have never
    written to, then the most promising ones still to research. People who didn't answer you are never here.
    """
    hours = hours or settings(db, owner_id).hours_per_week
    monday = today - timedelta(days=today.weekday())
    open_stage = Founder.stage.not_in(NOT_NOW)
    due = and_(Founder.next_action_on.is_not(None), Founder.next_action_on <= monday + timedelta(days=6))
    startup_first = case((Founder.venture_type == "startup", 0), else_=1)
    listed = _base(owner_id).where(*_where(Filters()), open_stage)
    later = or_(Founder.next_action_on.is_(None), Founder.next_action_on <= monday + timedelta(days=6))
    groups: list[tuple[str, Any]] = [
        (
            "due",
            listed.where(or_(due, and_(REACHED, Founder.research_status == "done")))
            .order_by(Founder.next_action_on.nulls_last(), Founder.score.desc(), Founder.id)
            .limit(40),
        ),
        (
            "engage",
            listed.where(~REACHED, later, Founder.research_status == "done", Founder.tier <= 3)
            .order_by(Founder.score.desc(), startup_first, Founder.id)
            .limit(30),
        ),
        (
            "research",
            listed.where(~REACHED, later, Founder.research_status == "none", COMPANY.is_not(None))
            .order_by(*research_order())
            .limit(3),
        ),
    ]
    items: list[WeeklyItem] = []
    seen: set[uuid.UUID] = set()
    planned, left_out = 0.0, 0
    for kind, stmt in groups:
        rows = [r for r in db.execute(stmt).all() if r[0].id not in seen]
        ids = [r[0].id for r in rows]
        known, plans = findings(db, ids), ideas(db, ids)
        for row, o in zip(rows, _build(db, owner_id, rows), strict=True):
            f: Founder = row[0]
            is_due = f.next_action_on is not None and f.next_action_on <= monday + timedelta(days=6)
            if o.reach in ("waiting", "blocked") and not is_due:
                continue
            if kind == "due" and not is_due and o.reach != "your_turn":
                continue
            seen.add(f.id)
            idea = next((i for i in plans[f.id] if i.status != "dropped"), None)
            plan = plan_out(f.plan)
            what: str = "reply" if kind == "due" and not is_due else kind
            if what == "reply":
                action, effort = "Answer their last message.", 0.25
                why = "They wrote last and are waiting for you."
            elif what == "due":
                action, effort = f.next_action or "Do the next step you planned.", 0.5
                why = "You set this date yourself."
                if o.reach == "waiting":
                    why += " They haven't answered your last message, so don't write again without a real reason."
            elif what == "research":
                action, effort = "Research them before deciding anything.", RESEARCH_HOURS
                why = o.status_reason or "Not researched yet."
            else:
                action, effort = _first_action(o, plan, idea)
                why = (
                    plan.reason
                    or (idea.why_it_matters if idea else None)
                    or "Researched, and worth a first step."
                )
            if len(items) >= MAX_WEEKLY or (items and planned + effort > hours and what != "reply"):
                left_out += kind == "engage"
                continue
            planned += effort
            items.append(
                WeeklyItem(
                    founder=o,
                    kind=what,
                    why=why,
                    company=o.summary,
                    opportunity=idea.title if idea else None,
                    contribution=plan.contribution or (idea.experiment if idea else None),
                    missing=_missing(known[f.id]),
                    strategy=plan.strategy,
                    first_action=action,
                    effort_hours=effort,
                    next_on=f.next_action_on or monday + timedelta(days=7 if what != "research" else 4),
                )
            )
    return Weekly(
        week_of=monday, hours=hours, planned_hours=round(planned, 1), items=items, left_out=left_out
    )


def research_order() -> list[Any]:
    """Who to research first: Pakistan and England, claimed founders before possible ones, known product companies."""
    return [
        case((Founder.venture_type == "startup", 0), else_=1),
        case((SEGMENT.in_(("pakistan", "england")), 0), else_=1),
        case((Founder.status.in_(("confirmed", "claimed")), 0), else_=1),
        case((or_(Founder.website.is_not(None), Company.website.is_not(None)), 0), else_=1),
        Contact.connected_on.desc().nulls_last(),
        Founder.id,
    ]

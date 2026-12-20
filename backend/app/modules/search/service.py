"""One search box for everything you've recorded (Phase 11).

Contacts, companies, outreach conversations (notes and message text), activities and notes, opportunities and saved
posts or research. Case-insensitive substring matching, owner-scoped, a few results per kind. A personal CRM holds
thousands of rows, not millions, so plain indexed scans are enough; no search engine is needed.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core import countries
from app.core.errors import UnprocessableError
from app.modules.activity.models import KIND_LABELS, OPEN, Activity
from app.modules.activity.status import (
    UNIFIED_LABELS,
    activity_status,
    opportunity_keys,
    opportunity_status,
    outreach_keys,
    outreach_status,
)
from app.modules.career.models import KINDS as OPPORTUNITY_KINDS
from app.modules.career.models import Opportunity, SavedItem
from app.modules.connections.filters import escape_like
from app.modules.contacts.models import Company, Contact
from app.modules.content.models import STATUS_LABELS as POST_STATUS_LABELS
from app.modules.content.models import ContentPost
from app.modules.outreach.models import PURPOSE_LABELS, Outreach, OutreachMessage

TYPES: tuple[tuple[str, str], ...] = (
    ("contact", "People"),
    ("company", "Companies"),
    ("outreach", "Conversations"),
    ("activity", "Activities and notes"),
    ("opportunity", "Opportunities"),
    ("saved", "Saved posts and research"),
    ("post", "Your LinkedIn posts"),
)
TYPE_KEYS = tuple(k for k, _ in TYPES)
# Kinds that have a work status; a status filter leaves the others out.
WITH_STATUS = ("outreach", "activity", "opportunity")
OPPORTUNITY_KIND_LABELS = dict(OPPORTUNITY_KINDS)
_Date = date  # Hit has a field named "date"


@dataclass
class Hit:
    type: str
    id: uuid.UUID
    title: str
    subtitle: str | None = None
    snippet: str | None = None
    date: _Date | None = None
    status: str | None = None
    status_label: str | None = None
    contact_id: uuid.UUID | None = None


@dataclass
class Group:
    type: str
    label: str
    total: int
    hits: list[Hit] = field(default_factory=list)


def _snippet(text: str | None, needle: str, width: int = 70) -> str | None:
    if not text:
        return None
    flat = " ".join(text.split())
    i = flat.lower().find(needle)
    if i < 0:
        return None
    start, end = max(0, i - width), min(len(flat), i + len(needle) + width)
    return ("…" if start else "") + flat[start:end] + ("…" if end < len(flat) else "")


def _first_snippet(needle: str, *texts: str | None) -> str | None:
    for t in texts:
        s = _snippet(t, needle)
        if s:
            return s
    return None


def _like(col: Any, like: str) -> Any:
    return func.lower(col).like(like, escape="\\")


def _day(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=UTC)


_VERBS = re.compile(r"^(?:(?:show|find|list|get|give)(?: me)?|who (?:is|are)|which)\s+", re.I)
_IN = re.compile(
    r"^(?P<who>.*?)\s*\b(?:who (?:are|live|work)\s+)?(?:from|in|based in|located in|living in|working in)\s+"
    r"(?P<place>[^,]+?)\s*[?.!]*$",
    re.I,
)
_FILLER = {
    "people",
    "persons",
    "contacts",
    "connections",
    "profiles",
    "everyone",
    "anyone",
    "all",
    "my",
    "of",
    "the",
}
_BARE_CODES = {
    "UK",
    "USA",
    "UAE",
    "KSA",
}  # short forms people type on their own; other codes need "in"/"from"


@dataclass
class Place:
    country: str
    people_only: bool  # "people in Pakistan": only people; a bare "Pakistan": people and companies there too
    role: list[str] = field(default_factory=list)  # "recruiters in Pakistan": words their title must contain


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def place_intent(q: str) -> Place | None:
    """A search that asks for a country ("people from Pakistan", "recruiters in PK", "Pakistan") as a country,
    not as text. Only an exact country name, alias or code counts; anything else stays a text search."""
    text = _VERBS.sub("", " ".join(q.split()))
    m = _IN.match(text)
    if m:
        named = countries.normalize(m["place"])
        if named is None:
            return None  # "people in Lahore": not a country, so plain text
        words = [w for w in re.findall(r"[\w+#.-]+", m["who"].lower()) if w not in _FILLER]
        return Place(named, people_only=True, role=[_singular(w) for w in words])
    bare = text.strip(" ?.!")
    if len(bare) <= 3 and bare.upper() not in _BARE_CODES:
        return None  # "AI", "IT", "ML" are words, not Anguilla, Italy or Mali
    named = countries.normalize(bare)
    return Place(named, people_only=False) if named else None


def search(
    db: Session,
    owner_id: uuid.UUID,
    q: str,
    today: date,
    *,
    types: tuple[str, ...] = TYPE_KEYS,
    since: date | None = None,
    until: date | None = None,
    status: str | None = None,
    limit: int = 5,
) -> list[Group]:
    needle = " ".join(q.split()).lower()
    if len(needle) < 2:
        raise UnprocessableError("search.too_short", "Type at least 2 characters.")
    like = f"%{escape_like(needle)}%"
    place = place_intent(q)
    if place and place.people_only:
        types = tuple(t for t in types if t == "contact")
    if status:
        types = tuple(t for t in types if t in WITH_STATUS)
    hi = until + timedelta(days=1) if until else None
    groups: list[Group] = []

    def window(col: Any, is_datetime: bool) -> list[Any]:
        c: list[Any] = []
        if since:
            c.append(col >= (_day(since) if is_datetime else since))
        if hi:
            c.append(col < (_day(hi) if is_datetime else hi))
        return c

    def run(type_: str, stmt: Any, where: list[Any], order: list[Any]) -> list[Any]:
        total = db.scalar(select(func.count()).select_from(stmt.where(*where).subquery())) or 0
        rows = db.execute(stmt.where(*where).order_by(*order).limit(limit)).all()
        groups.append(Group(type_, dict(TYPES)[type_], int(total)))
        return list(rows)

    if "contact" in types:
        rows = run(
            "contact",
            select(Contact),
            [
                Contact.owner_id == owner_id,
                # A country is matched on the person's country only, never on a word in a title or company name.
                and_(
                    Contact.country == place.country,
                    *(Contact.search_text.like(f"%{escape_like(w)}%", escape="\\") for w in place.role),
                )
                if place
                else or_(
                    _like(Contact.full_name, like),
                    _like(Contact.position, like),
                    _like(Contact.company_name, like),
                ),
                *window(Contact.connected_on, False),
            ],
            [Contact.full_name.asc().nulls_last(), Contact.id],
        )
        groups[-1].hits = [
            Hit(
                "contact",
                c.id,
                c.full_name or "(no name)",
                " · ".join(x for x in (c.position, c.company_name) if x) or None,
                date=c.connected_on,
                contact_id=c.id,
            )
            for (c,) in rows
        ]

    if "company" in types and not since and not until:
        rows = run(
            "company",
            select(Company),
            [
                Company.owner_id == owner_id,
                Company.hq_country == place.country
                if place
                else or_(_like(Company.name, like), _like(Company.industry, like)),
            ],
            [Company.name.asc(), Company.id],
        )
        groups[-1].hits = [
            Hit("company", c.id, c.name, " · ".join(x for x in (c.industry, c.hq_country) if x) or None)
            for (c,) in rows
        ]

    if "outreach" in types:
        body_match = exists(
            select(OutreachMessage.id).where(
                OutreachMessage.outreach_id == Outreach.id,
                or_(_like(OutreachMessage.body, like), _like(OutreachMessage.subject, like)),
            )
        )
        where = [
            Outreach.owner_id == owner_id,
            or_(_like(Outreach.notes, like), _like(Contact.full_name, like), body_match),
            *window(func.coalesce(Outreach.last_contacted_at, Outreach.created_at), True),
        ]
        if status:
            where.append(Outreach.status.in_(outreach_keys(status)))
        rows = run(
            "outreach",
            select(Outreach, Contact).join(Contact, Contact.id == Outreach.contact_id),
            where,
            [func.coalesce(Outreach.last_contacted_at, Outreach.created_at).desc(), Outreach.id],
        )
        hits = []
        for o, c in rows:
            st = outreach_status(o, today)
            if status and st != status:
                continue
            text = db.scalar(
                select(OutreachMessage.body)
                .where(OutreachMessage.outreach_id == o.id, _like(OutreachMessage.body, like))
                .order_by(OutreachMessage.created_at.desc())
                .limit(1)
            )
            hits.append(
                Hit(
                    "outreach",
                    o.id,
                    f"{PURPOSE_LABELS.get(o.purpose, o.purpose)}: {c.full_name or 'someone'}",
                    c.company_name,
                    _first_snippet(needle, text, o.notes),
                    (o.last_contacted_at or o.created_at).date(),
                    st,
                    UNIFIED_LABELS[st],
                    c.id,
                )
            )
        groups[-1].hits = hits

    if "activity" in types:
        when = func.coalesce(Activity.occurred_at, Activity.created_at)
        where = [
            Activity.owner_id == owner_id,
            or_(_like(Activity.title, like), _like(Activity.details, like), _like(Activity.with_name, like)),
            *window(when, True),
        ]
        if status == "follow_up_due":
            where += [Activity.status.in_(OPEN), Activity.follow_up_on <= today]
        elif status:
            where.append(Activity.status == status)
        rows = run("activity", select(Activity), where, [when.desc(), Activity.id])
        groups[-1].hits = []
        for (a,) in rows:
            st = activity_status(a, today)
            groups[-1].hits.append(
                Hit(
                    "activity",
                    a.id,
                    a.title,
                    KIND_LABELS.get(a.kind, a.kind) + (f" · {a.with_name}" if a.with_name else ""),
                    _first_snippet(needle, a.details),
                    a.due_on or (a.occurred_at or a.created_at).date(),  # a task: its due date
                    st,
                    UNIFIED_LABELS[st],
                    a.contact_id,
                )
            )

    if "opportunity" in types:
        when_o = func.coalesce(Opportunity.applied_on, Opportunity.discovered_on)
        where = [
            Opportunity.owner_id == owner_id,
            or_(
                _like(Opportunity.title, like),
                _like(Opportunity.company_name, like),
                _like(Opportunity.notes, like),
                _like(Opportunity.next_action, like),
                _like(Opportunity.country, like),
            ),
            *window(when_o, False),
        ]
        if status == "follow_up_due":
            where += [
                Opportunity.status.in_(opportunity_keys(status)),
                Opportunity.next_action_on <= today,
            ]
        elif status:
            where.append(Opportunity.status.in_(opportunity_keys(status)))
        rows = run("opportunity", select(Opportunity), where, [when_o.desc().nulls_last(), Opportunity.id])
        groups[-1].hits = []
        for (o,) in rows:
            st = opportunity_status(o, today)
            groups[-1].hits.append(
                Hit(
                    "opportunity",
                    o.id,
                    o.title,
                    " · ".join(x for x in (o.company_name, OPPORTUNITY_KIND_LABELS.get(o.kind, o.kind)) if x),
                    _first_snippet(needle, o.notes, o.next_action),
                    o.applied_on or o.discovered_on,
                    st,
                    UNIFIED_LABELS[st],
                    o.contact_id,
                )
            )

    if "saved" in types:
        when_s = func.coalesce(SavedItem.saved_at, SavedItem.created_at)
        rows = run(
            "saved",
            select(SavedItem),
            [
                SavedItem.owner_id == owner_id,
                or_(
                    _like(SavedItem.title, like),
                    _like(SavedItem.notes, like),
                    _like(SavedItem.summary, like),
                    _like(SavedItem.author, like),
                    _like(SavedItem.url, like),
                ),
                *window(when_s, True),
            ],
            [when_s.desc(), SavedItem.id],
        )
        groups[-1].hits = [
            Hit(
                "saved",
                it.id,
                it.title or ("Saved LinkedIn post" if it.kind == "post" else "Saved item"),
                it.author,
                _first_snippet(needle, it.notes, it.summary),
                (it.saved_at or it.created_at).date(),
                contact_id=it.contact_id,
            )
            for (it,) in rows
        ]

    if "post" in types:
        day = func.coalesce(
            func.date(ContentPost.published_at), ContentPost.planned_for, func.date(ContentPost.created_at)
        )
        rows = run(
            "post",
            select(ContentPost),
            [
                ContentPost.owner_id == owner_id,
                or_(
                    _like(ContentPost.title, like),
                    _like(ContentPost.body, like),
                    _like(ContentPost.notes, like),
                ),
                *window(day, False),
            ],
            [day.desc(), ContentPost.id],
        )
        groups[-1].hits = [
            Hit(
                "post",
                p.id,
                p.title,
                POST_STATUS_LABELS[p.status],
                _first_snippet(needle, p.body, p.notes),
                p.published_at.date() if p.published_at else p.planned_for,
            )
            for (p,) in rows
        ]

    if not status:
        return groups
    # With a status filter the counts above are an upper bound for follow-up dates; keep what matched exactly.
    for g in groups:
        g.hits = [h for h in g.hits if h.status == status]
    return [g for g in groups if g.total]

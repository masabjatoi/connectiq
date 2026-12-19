"""Analytics (Phase 10): everything counted from your records, for a date range you choose. Nothing is estimated
except AI cost, and only when you set prices."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Date, case, cast, func, select
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.modules.archive.models import Message
from app.modules.career.models import APPLIED_OR_LATER, KINDS, STATUSES, Opportunity, ResumeVersion
from app.modules.contacts.models import Contact
from app.modules.outreach.models import PURPOSE_LABELS, Outreach, OutreachMessage
from app.modules.usage import service as usage

MAX_DAYS = 731
POSITIVE = ("interested", "meeting_scheduled", "opportunity_identified")


def _week(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _start(d: date) -> datetime:
    return datetime.combine(d, time.min, UTC)


def report(
    db: Session, owner_id: uuid.UUID, since: date, until: date, country: str | None = None
) -> dict[str, Any]:
    if until < since:
        raise UnprocessableError("analytics.range", "The end date is before the start date.")
    if (until - since).days > MAX_DAYS:
        raise UnprocessableError("analytics.range", "Choose a range of two years or less.")
    lo, hi = _start(since), _start(until + timedelta(days=1))
    country_ids = None
    if country:
        country_ids = select(Contact.id).where(Contact.owner_id == owner_id, Contact.country == country)

    weeks: dict[date, dict[str, int]] = {}
    w = _week(since)
    while w <= until:
        weeks[w] = {
            "outreach_sent": 0,
            "replies": 0,
            "linkedin_sent": 0,
            "linkedin_received": 0,
            "applications": 0,
            "opportunities": 0,
            "new_connections": 0,
        }
        w += timedelta(days=7)

    def add(rows: Any, field: str) -> None:
        for d, n in rows:
            if d is None:
                continue
            wk = _week(d)
            if wk in weeks:
                weeks[wk][field] += int(n)

    # Outreach you logged (sent and replies).
    day = cast(OutreachMessage.occurred_at, Date)
    q = (
        select(day, OutreachMessage.state, func.count())
        .join(Outreach, Outreach.id == OutreachMessage.outreach_id)
        .where(
            Outreach.owner_id == owner_id,
            OutreachMessage.state.in_(("sent", "received")),
            OutreachMessage.occurred_at >= lo,
            OutreachMessage.occurred_at < hi,
        )
        .group_by(day, OutreachMessage.state)
    )
    if country_ids is not None:
        q = q.where(Outreach.contact_id.in_(country_ids))
    for d, state, n in db.execute(q):
        add([(d, n)], "outreach_sent" if state == "sent" else "replies")

    # LinkedIn messages from the archive (no country filter: conversations aren't always linked to a contact).
    mday = cast(Message.sent_at, Date)
    if country_ids is None:
        for d, direction, n in db.execute(
            select(mday, Message.direction, func.count())
            .where(Message.owner_id == owner_id, Message.sent_at >= lo, Message.sent_at < hi)
            .group_by(mday, Message.direction)
        ):
            add([(d, n)], "linkedin_sent" if direction == "outbound" else "linkedin_received")

    opp = [Opportunity.owner_id == owner_id]
    if country:
        opp.append(Opportunity.country == country)
    add(
        db.execute(
            select(Opportunity.applied_on, func.count())
            .where(*opp, Opportunity.applied_on >= since, Opportunity.applied_on <= until)
            .group_by(Opportunity.applied_on)
        ),
        "applications",
    )
    add(
        db.execute(
            select(Opportunity.discovered_on, func.count())
            .where(*opp, Opportunity.discovered_on >= since, Opportunity.discovered_on <= until)
            .group_by(Opportunity.discovered_on)
        ),
        "opportunities",
    )
    con = [Contact.owner_id == owner_id, Contact.connected_on >= since, Contact.connected_on <= until]
    if country:
        con.append(Contact.country == country)
    add(
        db.execute(select(Contact.connected_on, func.count()).where(*con).group_by(Contact.connected_on)),
        "new_connections",
    )

    # Application funnel: opportunities found in the range, by where they are now.
    in_range = (
        *opp,
        func.coalesce(Opportunity.applied_on, Opportunity.discovered_on) >= since,
        func.coalesce(Opportunity.applied_on, Opportunity.discovered_on) <= until,
    )
    by_status = dict(
        db.execute(
            select(Opportunity.status, func.count()).where(*in_range).group_by(Opportunity.status)
        ).all()
    )
    by_kind = dict(
        db.execute(select(Opportunity.kind, func.count()).where(*in_range).group_by(Opportunity.kind)).all()
    )
    reached_interview = ("interviewing", "offer", "accepted")
    resumes = [
        {
            "resume_id": rid,
            "name": name or "No resume recorded",
            "applications": int(n),
            "interviews": int(i),
            "offers": int(o),
        }
        for rid, name, n, i, o in db.execute(
            select(
                Opportunity.resume_version_id,
                ResumeVersion.name,
                func.count(),
                func.count().filter(Opportunity.status.in_(reached_interview)),
                func.count().filter(Opportunity.status.in_(("offer", "accepted"))),
            )
            .outerjoin(ResumeVersion, ResumeVersion.id == Opportunity.resume_version_id)
            .where(*in_range, Opportunity.status.in_(APPLIED_OR_LATER))
            .group_by(Opportunity.resume_version_id, ResumeVersion.name)
            .order_by(func.count().desc())
        )
    ]

    # Outreach by purpose, for outreach started in the range.
    sent_any = (
        select(OutreachMessage.outreach_id)
        .where(OutreachMessage.state == "sent")
        .group_by(OutreachMessage.outreach_id)
        .subquery()
    )
    got_any = (
        select(OutreachMessage.outreach_id)
        .where(OutreachMessage.state == "received")
        .group_by(OutreachMessage.outreach_id)
        .subquery()
    )
    oq = (
        select(
            Outreach.purpose,
            func.count(),
            func.count(sent_any.c.outreach_id),
            func.count(case((sent_any.c.outreach_id.is_not(None) & got_any.c.outreach_id.is_not(None), 1))),
            func.count().filter(Outreach.status.in_(POSITIVE)),
        )
        .outerjoin(sent_any, sent_any.c.outreach_id == Outreach.id)
        .outerjoin(got_any, got_any.c.outreach_id == Outreach.id)
        .where(Outreach.owner_id == owner_id, Outreach.created_at >= lo, Outreach.created_at < hi)
        .group_by(Outreach.purpose)
    )
    if country_ids is not None:
        oq = oq.where(Outreach.contact_id.in_(country_ids))
    purposes = [
        {
            "purpose": p,
            "label": PURPOSE_LABELS.get(p, p),
            "records": int(n),
            "sent": int(s),
            "replied": int(r),
            "positive": int(pos),
            "response_rate": round(int(r) / int(s), 3) if int(s) else None,
        }
        for p, n, s, r, pos in db.execute(oq)
    ]

    totals, per_feature, per_day = usage.summary(db, owner_id, since)
    per_day = [d for d in per_day if d["date"] <= until]  # type: ignore[operator]
    countries = [
        c
        for (c,) in db.execute(
            select(Contact.country)
            .where(Contact.owner_id == owner_id, Contact.country.is_not(None))
            .group_by(Contact.country)
            .order_by(func.count().desc())
            .limit(50)
        )
    ]
    sent = sum(w["outreach_sent"] for w in weeks.values())
    replies = sum(w["replies"] for w in weeks.values())
    return {
        "since": since,
        "until": until,
        "country": country,
        "countries": countries,
        "weeks": [{"week": k, **v} for k, v in weeks.items()],
        "totals": {
            "outreach_sent": sent,
            "replies": replies,
            "linkedin_sent": sum(w["linkedin_sent"] for w in weeks.values()),
            "linkedin_received": sum(w["linkedin_received"] for w in weeks.values()),
            "applications": sum(w["applications"] for w in weeks.values()),
            "opportunities": sum(w["opportunities"] for w in weeks.values()),
            "new_connections": sum(w["new_connections"] for w in weeks.values()),
        },
        "funnel": [{"status": k, "label": v, "count": int(by_status.get(k, 0))} for k, v in STATUSES],
        "kinds": [
            {"kind": k, "label": v, "count": int(by_kind.get(k, 0))} for k, v in KINDS if by_kind.get(k)
        ],
        "resumes": resumes,
        "purposes": purposes,
        "usage": {
            "totals": totals.__dict__,
            "features": {f: t.__dict__ for f, t in per_feature.items()},
            "days": per_day,
            "prices_set": usage.prices().input_per_mtok is not None,
        },
    }

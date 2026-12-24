"""Opportunities and applications, interview stages, resume versions and saved items (Phase 10)."""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError, not_found
from app.modules.career.models import (
    CLOSED,
    InterviewStage,
    Opportunity,
    ResumeVersion,
    SavedItem,
    SavedMedia,
)
from app.modules.connections.filters import escape_like
from app.modules.connections.normalize import company_key
from app.modules.contacts import resolve
from app.modules.contacts.models import Company, Contact

_LINKEDIN_JOB = re.compile(r"linkedin\.com/(?:[a-z]{2,3}/)?jobs/view/(?:[^/?#]*?-)?(\d{5,})", re.I)
_LINKEDIN_JOB_QUERY = re.compile(r"linkedin\.com/jobs/.*[?&]currentJobId=(\d{5,})", re.I)
_LINKEDIN_POST = re.compile(r"urn:li:(?:activity|share|ugcPost):(\d{8,})", re.I)
_LINKEDIN_POST_SLUG = re.compile(r"linkedin\.com/posts/[^?#]*?-(?:activity|share|ugcPost)-(\d{8,})", re.I)


def _now() -> datetime:
    return datetime.now(UTC)


def external_key(url: str | None) -> str | None:
    """A stable id for a LinkedIn job or post link, so the same one is never added twice, however the link is
    written. Other links have none (their exact text is compared instead)."""
    if not url:
        return None
    for pattern, prefix in ((_LINKEDIN_JOB, "linkedin-job"), (_LINKEDIN_JOB_QUERY, "linkedin-job")):
        m = pattern.search(url)
        if m:
            return f"{prefix}:{m.group(1)}"
    for pattern in (_LINKEDIN_POST, _LINKEDIN_POST_SLUG):
        m = pattern.search(url)
        if m:
            return f"linkedin-post:{m.group(1)}"
    return None


def company_id_for(db: Session, owner_id: uuid.UUID, name: str | None) -> uuid.UUID | None:
    """The shared company record for this name, created when it doesn't exist yet."""
    key = company_key(name)
    if not key or not name:
        return None
    return resolve._company_ids(db, owner_id, {key: name.strip()})[key]


def _owned(db: Session, model: Any, owner_id: uuid.UUID, id_: uuid.UUID | None) -> Any:
    if id_ is None:
        return None
    row = db.scalars(select(model).where(model.id == id_, model.owner_id == owner_id)).first()
    if row is None:
        raise not_found()
    return row


# --- Resumes ---------------------------------------------------------------------------------------------------


def resumes(db: Session, owner_id: uuid.UUID) -> list[tuple[ResumeVersion, int]]:
    used = (
        select(Opportunity.resume_version_id, func.count().label("n"))
        .where(Opportunity.owner_id == owner_id, Opportunity.resume_version_id.is_not(None))
        .group_by(Opportunity.resume_version_id)
        .subquery()
    )
    rows = db.execute(
        select(ResumeVersion, func.coalesce(used.c.n, 0))
        .outerjoin(used, used.c.resume_version_id == ResumeVersion.id)
        .where(ResumeVersion.owner_id == owner_id)
        .order_by(ResumeVersion.is_default.desc(), ResumeVersion.name)
    ).all()
    return [(r, int(n)) for r, n in rows]


def _resume_name_taken(
    db: Session, owner_id: uuid.UUID, name: str, except_id: uuid.UUID | None = None
) -> bool:
    q = select(ResumeVersion.id).where(
        ResumeVersion.owner_id == owner_id, func.lower(ResumeVersion.name) == name.strip().lower()
    )
    if except_id:
        q = q.where(ResumeVersion.id != except_id)
    return db.scalar(q) is not None


def _only_default(db: Session, owner_id: uuid.UUID, keep: uuid.UUID) -> None:
    db.execute(
        update(ResumeVersion)
        .where(ResumeVersion.owner_id == owner_id, ResumeVersion.id != keep)
        .values(is_default=False)
    )


def save_resume(
    db: Session, owner_id: uuid.UUID, values: dict[str, Any], resume_id: uuid.UUID | None = None
) -> ResumeVersion:
    r: ResumeVersion = (
        _owned(db, ResumeVersion, owner_id, resume_id) if resume_id else ResumeVersion(owner_id=owner_id)
    )
    name = values.get("name", r.name)
    if name is not None and _resume_name_taken(db, owner_id, name, r.id):
        raise ConflictError("career.resume_exists", "You already have a resume with that name.")
    for k, v in values.items():
        setattr(r, k, v)
    if resume_id is None:
        db.add(r)
    db.flush()
    if r.is_default:
        _only_default(db, owner_id, r.id)
    db.commit()
    return r


def delete_resume(db: Session, owner_id: uuid.UUID, resume_id: uuid.UUID) -> None:
    """Applications that used it keep everything else; their resume becomes unknown."""
    db.delete(_owned(db, ResumeVersion, owner_id, resume_id))
    db.commit()


# --- Opportunities ---------------------------------------------------------------------------------------------


@dataclass
class OpportunityFilters:
    status: str | None = None
    kind: str | None = None
    q: str | None = None
    open_only: bool = False
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    resume_version_id: uuid.UUID | None = None
    applied: bool = False


def _filters(owner_id: uuid.UUID, f: OpportunityFilters) -> list[Any]:
    from app.modules.career.models import APPLIED_OR_LATER

    c: list[Any] = [Opportunity.owner_id == owner_id]
    if f.status:
        c.append(Opportunity.status == f.status)
    if f.kind:
        c.append(Opportunity.kind == f.kind)
    if f.open_only:
        c.append(Opportunity.status.not_in(CLOSED))
    if f.applied:
        c.append(Opportunity.status.in_(APPLIED_OR_LATER))
    if f.company_id:
        c.append(Opportunity.company_id == f.company_id)
    if f.contact_id:
        c.append(Opportunity.contact_id == f.contact_id)
    if f.resume_version_id:
        c.append(Opportunity.resume_version_id == f.resume_version_id)
    if f.q and f.q.strip():
        like = f"%{escape_like(f.q.strip().lower())}%"
        c.append(
            or_(
                func.lower(Opportunity.title).like(like, escape="\\"),
                func.lower(func.coalesce(Opportunity.company_name, "")).like(like, escape="\\"),
                func.lower(func.coalesce(Opportunity.notes, "")).like(like, escape="\\"),
                func.lower(func.coalesce(Opportunity.country, "")).like(like, escape="\\"),
            )
        )
    return c


def list_opportunities(
    db: Session, owner_id: uuid.UUID, f: OpportunityFilters, offset: int, limit: int
) -> tuple[list[Opportunity], int]:
    where = and_(*_filters(owner_id, f))
    total = db.scalar(select(func.count()).select_from(Opportunity).where(where)) or 0
    rows = list(
        db.scalars(
            select(Opportunity)
            .where(where)
            .order_by(
                Opportunity.next_action_on.asc().nulls_last(),
                func.coalesce(Opportunity.applied_on, Opportunity.discovered_on).desc().nulls_last(),
                Opportunity.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
    )
    return rows, total


def status_counts(db: Session, owner_id: uuid.UUID) -> dict[str, int]:
    return {
        s: int(n)
        for s, n in db.execute(
            select(Opportunity.status, func.count())
            .where(Opportunity.owner_id == owner_id)
            .group_by(Opportunity.status)
        )
    }


def get_opportunity(db: Session, owner_id: uuid.UUID, opportunity_id: uuid.UUID) -> Opportunity:
    o: Opportunity = _owned(db, Opportunity, owner_id, opportunity_id)
    return o


def stages(db: Session, opportunity_id: uuid.UUID) -> list[InterviewStage]:
    return list(
        db.scalars(
            select(InterviewStage)
            .where(InterviewStage.opportunity_id == opportunity_id)
            .order_by(InterviewStage.position, InterviewStage.created_at)
        )
    )


def _duplicate(
    db: Session, owner_id: uuid.UUID, url: str | None, except_id: uuid.UUID | None = None
) -> uuid.UUID | None:
    if not url:
        return None
    key = external_key(url)
    q = select(Opportunity.id).where(
        Opportunity.owner_id == owner_id,
        Opportunity.external_key == key if key else Opportunity.source_url == url.strip(),
    )
    if except_id:
        q = q.where(Opportunity.id != except_id)
    found: uuid.UUID | None = db.scalar(q)
    return found


def _apply_status(o: Opportunity, status: str, today: date) -> None:
    if status == o.status:
        return
    o.status = status
    if status in ("applied", "interviewing", "offer", "accepted") and o.applied_on is None:
        o.applied_on = today
    o.closed_at = _now() if status in CLOSED else None


def save_opportunity(
    db: Session,
    owner_id: uuid.UUID,
    values: dict[str, Any],
    today: date,
    opportunity_id: uuid.UUID | None = None,
) -> Opportunity:
    o: Opportunity = (
        _owned(db, Opportunity, owner_id, opportunity_id)
        if opportunity_id
        else Opportunity(owner_id=owner_id)
    )
    if "source_url" in values:
        dup = _duplicate(db, owner_id, values["source_url"], o.id)
        if dup is not None:
            raise ConflictError(
                "career.duplicate",
                "You already track this opportunity. Open that one instead.",
                details={"opportunity_id": str(dup)},
            )
        o.external_key = external_key(values["source_url"])
    _owned(db, Contact, owner_id, values.get("contact_id"))
    _owned(db, ResumeVersion, owner_id, values.get("resume_version_id"))
    status = values.pop("status", None)
    for k, v in values.items():
        setattr(o, k, v)
    if "company_name" in values:
        o.company_id = company_id_for(db, owner_id, values["company_name"])
    if opportunity_id is None:
        o.status = "saved"
        o.discovered_on = o.discovered_on or today
        db.add(o)
    if status:
        _apply_status(o, status, today)
    if not o.title or not o.title.strip():
        raise UnprocessableError("career.no_title", "Give the opportunity a title.")
    db.commit()
    return o


def delete_opportunity(db: Session, owner_id: uuid.UUID, opportunity_id: uuid.UUID) -> None:
    db.delete(_owned(db, Opportunity, owner_id, opportunity_id))
    db.commit()


def save_stage(
    db: Session,
    owner_id: uuid.UUID,
    opportunity_id: uuid.UUID,
    values: dict[str, Any],
    today: date,
    stage_id: uuid.UUID | None = None,
) -> InterviewStage:
    o = get_opportunity(db, owner_id, opportunity_id)
    if stage_id:
        st: InterviewStage = _owned(db, InterviewStage, owner_id, stage_id)
        if st.opportunity_id != o.id:
            raise not_found()
    else:
        position = db.scalar(
            select(func.coalesce(func.max(InterviewStage.position), -1)).where(
                InterviewStage.opportunity_id == o.id
            )
        )
        st = InterviewStage(owner_id=owner_id, opportunity_id=o.id, position=int(position or -1) + 1)
        db.add(st)
        # A first interview moves an application along.
        if o.status in ("saved", "interested", "preparing", "applied"):
            _apply_status(o, "interviewing", today)
    for k, v in values.items():
        setattr(st, k, v)
    db.commit()
    return st


def delete_stage(db: Session, owner_id: uuid.UUID, opportunity_id: uuid.UUID, stage_id: uuid.UUID) -> None:
    st: InterviewStage = _owned(db, InterviewStage, owner_id, stage_id)
    if st.opportunity_id != opportunity_id:
        raise not_found()
    db.delete(st)
    db.commit()


# --- Saved items -----------------------------------------------------------------------------------------------


@dataclass
class ItemFilters:
    kind: str | None = None
    q: str | None = None
    contact_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    unread: bool = False  # no summary or notes yet
    hiring: bool = False  # posts offering work


def list_items(
    db: Session, owner_id: uuid.UUID, f: ItemFilters, offset: int, limit: int
) -> tuple[list[SavedItem], int]:
    c: list[Any] = [SavedItem.owner_id == owner_id]
    if f.kind:
        c.append(SavedItem.kind == f.kind)
    for col, v in (
        (SavedItem.contact_id, f.contact_id),
        (SavedItem.company_id, f.company_id),
        (SavedItem.opportunity_id, f.opportunity_id),
    ):
        if v:
            c.append(col == v)
    if f.unread:
        c += [SavedItem.summary.is_(None), SavedItem.notes.is_(None)]
    if f.hiring:
        c.append(SavedItem.data["post"]["hiring"].astext == "true")
    if f.q and f.q.strip():
        like = f"%{escape_like(f.q.strip().lower())}%"
        c.append(
            or_(
                *(
                    func.lower(func.coalesce(col, "")).like(like, escape="\\")
                    for col in (
                        SavedItem.title,
                        SavedItem.body,
                        SavedItem.summary,
                        SavedItem.notes,
                        SavedItem.author,
                        SavedItem.url,
                        SavedItem.data["post"]["author_headline"].astext,
                        SavedItem.data["post"]["repost"]["text"].astext,
                    )
                )
            )
        )
    where = and_(*c)
    total = db.scalar(select(func.count()).select_from(SavedItem).where(where)) or 0
    rows = list(
        db.scalars(
            select(SavedItem)
            .where(where)
            .order_by(func.coalesce(SavedItem.saved_at, SavedItem.created_at).desc(), SavedItem.id.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    return rows, total


def save_item(
    db: Session, owner_id: uuid.UUID, values: dict[str, Any], item_id: uuid.UUID | None = None
) -> SavedItem:
    it: SavedItem = _owned(db, SavedItem, owner_id, item_id) if item_id else SavedItem(owner_id=owner_id)
    if "url" in values and values["url"]:
        key = external_key(values["url"])
        q = select(SavedItem.id).where(
            SavedItem.owner_id == owner_id,
            SavedItem.external_key == key if key else SavedItem.url == values["url"],
        )
        if it.id:
            q = q.where(SavedItem.id != it.id)
        dup = db.scalar(q)
        if dup is not None:
            raise ConflictError(
                "career.item_exists", "You already saved this link.", details={"item_id": str(dup)}
            )
        it.external_key = key
    for col, model in (("contact_id", Contact), ("company_id", Company), ("opportunity_id", Opportunity)):
        _owned(db, model, owner_id, values.get(col))
    for k, v in values.items():
        setattr(it, k, v)
    if item_id is None:
        it.saved_at = it.saved_at or _now()
        db.add(it)
    if not (it.url or it.title or it.notes):
        raise UnprocessableError("career.empty_item", "Add a link, a title or a note.")
    db.commit()
    return it


def media_for(db: Session, rows: list[SavedItem]) -> dict[uuid.UUID, list[tuple[uuid.UUID, str]]]:
    """The pictures of these items, in order (ids and roles only; the bytes are served one by one)."""
    out: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = {}
    for item_id, media_id, role in db.execute(
        select(SavedMedia.item_id, SavedMedia.id, SavedMedia.role)
        .where(SavedMedia.item_id.in_([i.id for i in rows]))
        .order_by(SavedMedia.item_id, SavedMedia.position)
    ):
        out.setdefault(item_id, []).append((media_id, role))
    return out


def get_media(db: Session, owner_id: uuid.UUID, media_id: uuid.UUID) -> SavedMedia:
    m: SavedMedia = _owned(db, SavedMedia, owner_id, media_id)
    return m


def delete_item(db: Session, owner_id: uuid.UUID, item_id: uuid.UUID) -> None:
    db.delete(_owned(db, SavedItem, owner_id, item_id))
    db.commit()


# --- Display names for linked records --------------------------------------------------------------------------


def names(
    db: Session,
    owner_id: uuid.UUID,
    contacts: set[uuid.UUID] | None = None,
    companies: set[uuid.UUID] | None = None,
    resumes_: set[uuid.UUID] | None = None,
    opportunities: set[uuid.UUID] | None = None,
) -> dict[str, dict[uuid.UUID, str]]:
    out: dict[str, dict[uuid.UUID, str]] = {"contact": {}, "company": {}, "resume": {}, "opportunity": {}}
    for kind, ids, model, col in (
        ("contact", contacts, Contact, Contact.full_name),
        ("company", companies, Company, Company.name),
        ("resume", resumes_, ResumeVersion, ResumeVersion.name),
        ("opportunity", opportunities, Opportunity, Opportunity.title),
    ):
        ids = {i for i in ids or set() if i}
        if ids:
            out[kind] = {
                i: n or ""
                for i, n in db.execute(
                    select(model.id, col).where(model.owner_id == owner_id, model.id.in_(ids))
                )
            }
    return out


def names_for_opportunities(
    db: Session, owner_id: uuid.UUID, rows: list[Opportunity]
) -> dict[str, dict[uuid.UUID, str]]:
    return names(
        db,
        owner_id,
        contacts={o.contact_id for o in rows if o.contact_id},
        companies={o.company_id for o in rows if o.company_id},
        resumes_={o.resume_version_id for o in rows if o.resume_version_id},
    )


def names_for_items(
    db: Session, owner_id: uuid.UUID, rows: list[SavedItem]
) -> dict[str, dict[uuid.UUID, str]]:
    return names(
        db,
        owner_id,
        contacts={i.contact_id for i in rows if i.contact_id},
        companies={i.company_id for i in rows if i.company_id},
        opportunities={i.opportunity_id for i in rows if i.opportunity_id},
    )


def outreach_counts(db: Session, owner_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    from app.modules.outreach.models import Outreach

    if not ids:
        return {}
    return {
        i: int(n)
        for i, n in db.execute(
            select(Outreach.opportunity_id, func.count())
            .where(Outreach.owner_id == owner_id, Outreach.opportunity_id.in_(ids))
            .group_by(Outreach.opportunity_id)
        )
        if i is not None
    }


def save_research(
    db: Session,
    owner_id: uuid.UUID,
    connection_id: uuid.UUID,
    name: str,
    summary: str,
    data: dict[str, Any],
) -> SavedItem:
    """Keep a research result as a research note on the contact, so it can be read again without searching again.
    Every run is kept (nothing is overwritten); the newest is shown first."""
    from app.modules.connections.models import Connection

    profile_key = db.scalar(
        select(Connection.profile_key).where(Connection.id == connection_id, Connection.owner_id == owner_id)
    )
    contact = db.execute(
        select(Contact.id, Contact.company_id)
        .where(
            Contact.owner_id == owner_id,
            or_(Contact.latest_connection_id == connection_id, Contact.profile_key == profile_key)
            if profile_key
            else Contact.latest_connection_id == connection_id,
        )
        .limit(1)
    ).first()
    item = SavedItem(
        owner_id=owner_id,
        kind="research",
        title=f"Research: {name}"[:300],
        summary=summary,
        source="research",
        saved_at=_now(),
        contact_id=contact[0] if contact else None,
        company_id=contact[1] if contact else None,
        data=data,
    )
    db.add(item)
    db.flush()
    return item


def latest_research(db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID) -> SavedItem | None:
    found: SavedItem | None = db.scalars(
        select(SavedItem)
        .where(
            SavedItem.owner_id == owner_id, SavedItem.contact_id == contact_id, SavedItem.kind == "research"
        )
        .order_by(SavedItem.saved_at.desc().nulls_last(), SavedItem.id.desc())
        .limit(1)
    ).first()
    return found

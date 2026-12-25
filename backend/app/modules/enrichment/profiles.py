"""Profile lookup: where people are, from their public LinkedIn profiles (Bright Data), for the people you choose.

You pick the people: the top of a Daily Priorities ranking, or one contact. A run sends their profile URLs, and
nothing else, to Bright Data in batches, waits for the collection, and records each person's country and city as
`unverified` facts from source `provider`, with the profile URL as evidence and the profile's location text as the
note. Your own values stay ahead of them; a later lookup replaces only what an earlier lookup recorded. Nothing
else from the profile is stored.

One step per worker task: trigger a batch, check its progress, or save its results. The run's progress is saved
after every step, so a stop, a provider limit or a restart loses nothing.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import ConflictError, UnprocessableError
from app.core.logging import get_logger
from app.core.tasks import enqueue_after_commit
from app.db.base import uuid7
from app.db.session import unit_of_work
from app.modules.connections.normalize import normalize_profile_url
from app.modules.contacts import facts
from app.modules.contacts.models import Contact, ContactFact
from app.modules.enrichment import geo
from app.modules.enrichment.brightdata import ProviderError, get_source
from app.modules.enrichment.models import EnrichmentRun
from app.modules.priorities.models import ContactScore
from app.modules.priorities.service import current_model, objective
from app.modules.usage import service as usage

log = get_logger(__name__)
KIND = "profile_lookup"
TASK = "enrichment.lookup_profiles"
ACTOR = "provider:brightdata-profile-v1"
ACTIVE = ("queued", "processing")
BATCH = 50
MAX_PROFILES = 1000
MAX_WAITS = 60
CONFIDENCE = Decimal("0.85")
SETTLED = ("manually_verified", "verified")  # a country nobody needs to look up again


def _now() -> datetime:
    return datetime.now(UTC)


# --- Reading a record --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Found:
    key: str  # the profile's identity, "in/<slug>"
    url: str
    country: str | None
    city: str | None
    location: str | None  # the profile's own words, kept as the note
    failed: bool  # Bright Data couldn't collect it (dead page, private, limit); not charged


def _text(value: Any, limit: int = 200) -> str | None:
    s = " ".join(str(value).split()) if isinstance(value, str | int | float) else ""
    return s[:limit] or None


def _city(raw: str | None, country: str | None) -> str | None:
    """The first part of "Lahore, Punjab, Pakistan", unless it's a country or a region rather than a place."""
    if not raw:
        return None
    city = geo.standard_city(raw)
    if not city or len(city) > 60:
        return None
    return city


def parse(record: dict[str, Any]) -> Found | None:
    """One Bright Data record, or None if it doesn't name a LinkedIn profile we can match."""
    given = record.get("input")
    url = (
        record.get("input_url")
        or (given.get("url") if isinstance(given, dict) else None)
        or record.get("url")
    )
    profile = normalize_profile_url(url if isinstance(url, str) else None)
    if profile is None:
        return None
    if record.get("error") or record.get("error_code"):
        return Found(profile.key, profile.url, None, None, None, failed=True)
    location = _text(record.get("location"))
    city_text = _text(record.get("city"))
    country = geo.from_iso2(_text(record.get("country_code"), 4))
    if country is None:
        place = geo.find(location) or geo.find(city_text)
        country = place.country if place else None
    city = (
        _city(city_text, country) if city_text and "," in city_text else _city(city_text or location, country)
    )
    if country is None:
        city = None  # a city with no country is too easy to misplace
    return Found(profile.key, profile.url, country, city, location or city_text, failed=False)


# --- Choosing people ---------------------------------------------------------------------------------------------


def pick(
    db: Session,
    owner_id: uuid.UUID,
    *,
    objective_key: str | None,
    contact_ids: list[uuid.UUID] | None,
    limit: int,
    redo: bool,
    everyone: bool = False,
) -> list[uuid.UUID]:
    """People to look up, best first: the given contacts, the top of an objective's current ranking, or everyone,
    newest connections first."""
    q = select(Contact.id).where(Contact.owner_id == owner_id, Contact.profile_url.is_not(None))
    if not redo:
        state = func.coalesce(Contact.field_status["country"].astext, "unknown")
        q = q.where(Contact.profile_looked_up_at.is_(None), state.not_in(SETTLED))
    if contact_ids:
        wanted = list(dict.fromkeys(contact_ids))[:MAX_PROFILES]
        found = set(db.scalars(q.where(Contact.id.in_(wanted))))
        return [c for c in wanted if c in found][:limit]
    if objective_key:
        objective(objective_key)  # 422 for an unknown objective
        model = current_model(db, owner_id, objective_key)
        q = (
            q.join(ContactScore, ContactScore.contact_id == Contact.id)
            .where(ContactScore.model_id == model.id, ContactScore.is_current.is_(True))
            .order_by(ContactScore.score.desc(), Contact.id)
        )
        return list(db.scalars(q.limit(limit)))
    if everyone:
        return list(db.scalars(q.order_by(Contact.connected_on.desc().nulls_last(), Contact.id).limit(limit)))
    raise UnprocessableError(
        "profiles.no_selection", "Choose an objective's ranking or the people to look up."
    )


def estimate(
    db: Session,
    owner_id: uuid.UUID,
    *,
    objective_key: str | None,
    contact_ids: list[uuid.UUID] | None,
    limit: int,
    redo: bool,
    everyone: bool = False,
) -> dict[str, Any]:
    n = len(
        pick(
            db,
            owner_id,
            objective_key=objective_key,
            contact_ids=contact_ids,
            limit=limit,
            redo=redo,
            everyone=everyone,
        )
    )
    price = get_settings().brightdata_price_per_profile
    return {
        "profiles": n,
        "cost": round(n * price, 2) if price is not None else None,
        "ready": get_source() is not None,
    }


# --- Runs --------------------------------------------------------------------------------------------------------


def start(
    db: Session,
    owner_id: uuid.UUID,
    *,
    objective_key: str | None,
    contact_ids: list[uuid.UUID] | None,
    limit: int,
    redo: bool,
    everyone: bool = False,
) -> EnrichmentRun:
    if get_source() is None:
        raise UnprocessableError(
            "profiles.not_set_up", "Profile lookup needs a Bright Data API key (BRIGHTDATA_API_KEY in .env)."
        )
    busy = db.scalar(
        select(EnrichmentRun.id).where(
            EnrichmentRun.owner_id == owner_id, EnrichmentRun.kind == KIND, EnrichmentRun.status.in_(ACTIVE)
        )
    )
    if busy is not None:
        raise ConflictError(
            "profiles.busy", "A profile lookup is already going.", details={"run_id": str(busy)}
        )
    ids = pick(
        db,
        owner_id,
        objective_key=objective_key,
        contact_ids=contact_ids,
        limit=min(limit, MAX_PROFILES),
        redo=redo,
        everyone=everyone,
    )
    if not ids:
        raise UnprocessableError(
            "profiles.nothing",
            "Everyone chosen was looked up already, has no profile link, or has a country you confirmed.",
        )
    run = EnrichmentRun(
        id=uuid7(),
        owner_id=owner_id,
        kind=KIND,
        item_ids=[str(c) for c in ids],
        total=len(ids),
        summary={"objective": objective_key, "redo": redo, "found": 0, "failed": 0},
    )
    db.add(run)
    db.flush()
    enqueue_after_commit(db, TASK, (str(run.id),))
    return run


def _finish(run_id: uuid.UUID, status: str, code: str | None, message: str | None) -> None:
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is not None and run.status in ACTIVE:
            run.status, run.finished_at, run.error_code, run.error_message = status, _now(), code, message


def _set_summary(run_id: uuid.UUID, **changes: Any) -> None:
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is not None:
            run.summary = {**(run.summary or {}), **changes}


def step(run_id: uuid.UUID) -> float | None:
    """Do the run's next step. Returns seconds to wait before the next step, or None when the run is over."""
    poll = get_settings().brightdata_poll_seconds
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is None or run.kind != KIND or run.status not in ACTIVE:
            return None
        if run.status == "queued":
            run.status, run.started_at = "processing", _now()
        summary = dict(run.summary or {})
        snapshot = summary.get("snapshot_id")
        waits = int(summary.get("waits", 0))
        batch = [uuid.UUID(c) for c in run.item_ids[run.processed : run.processed + BATCH]]
        if not snapshot and not batch:
            run.status, run.finished_at = "completed", _now()
            return None
        urls = dict(
            db.execute(
                select(Contact.id, Contact.profile_url).where(
                    Contact.id.in_(batch), Contact.owner_id == run.owner_id, Contact.profile_url.is_not(None)
                )
            )
            .tuples()
            .all()
        )
    source = get_source()
    if source is None:
        _finish(run_id, "failed", "profiles.not_set_up", "The Bright Data API key is no longer set up.")
        return None
    try:
        if not snapshot:
            if not urls:  # everyone in this batch lost their profile link
                _save(run_id, [], 0)
                return 0
            snapshot_id = source.trigger([u for c in batch if (u := urls.get(c))])  # best first
            _set_summary(run_id, snapshot_id=snapshot_id)
            return poll
        state = source.progress(str(snapshot))
        if state in ("failed", "canceled"):
            log.warning("profiles.snapshot_failed", run_id=str(run_id), state=state)
            _save(run_id, [], 0, failed_batch=True)
            return 0
        if state != "ready":
            return poll
        records = source.download(str(snapshot))
        if records is None:
            return poll
    except ProviderError as exc:
        if exc.retry_after is not None and waits < MAX_WAITS:
            _set_summary(run_id, waits=waits + 1)
            log.info("profiles.waiting", run_id=str(run_id), code=exc.code, seconds=exc.retry_after)
            return exc.retry_after
        log.warning("profiles.stopped", run_id=str(run_id), code=exc.code)
        _finish(run_id, "stopped", exc.code, exc.message)
        return None
    found = [f for f in (parse(r) for r in records) if f is not None]
    charged = _save(run_id, found, len(records))
    owner = _owner(run_id)
    if owner is not None:
        for _ in range(charged):
            usage.record(owner, "enrichment", "profile", source.name)
    return 0


def _owner(run_id: uuid.UUID) -> uuid.UUID | None:
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id)
        return run.owner_id if run else None


def _save(run_id: uuid.UUID, found: list[Found], records: int, *, failed_batch: bool = False) -> int:
    """Record a finished batch. Returns the number of profiles Bright Data collected (what it charges for)."""
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is None or run.status not in ACTIVE:
            return 0
        owner_id = run.owner_id
        batch = [uuid.UUID(c) for c in run.item_ids[run.processed : run.processed + BATCH]]
        by_key = dict(
            db.execute(
                select(Contact.profile_key, Contact.id).where(
                    Contact.owner_id == owner_id, Contact.id.in_(batch)
                )
            )
            .tuples()
            .all()
        )
        located: dict[uuid.UUID, Found] = {}
        answered: set[uuid.UUID] = set()
        collected = 0
        for f in found:
            cid = by_key.get(f.key)
            if cid is None:
                continue
            answered.add(cid)
            if f.failed:
                continue
            collected += 1
            if f.country:
                located[cid] = f
        if located:
            # A newer lookup replaces what an earlier lookup recorded; nothing else is touched.
            db.execute(
                update(ContactFact)
                .where(
                    ContactFact.owner_id == owner_id,
                    ContactFact.contact_id.in_(list(located)),
                    ContactFact.actor == ACTOR,
                    ContactFact.superseded_at.is_(None),
                )
                .values(superseded_at=_now())
            )
            new: list[facts.NewFact] = []
            for cid, f in located.items():
                note = f'Public LinkedIn profile: "{f.location}"' if f.location else "Public LinkedIn profile"
                common = {"status": "unverified", "source": "provider", "note": note, "evidence_url": f.url}
                new.append(
                    facts.NewFact(cid, "country", f.country, confidence=CONFIDENCE, actor=ACTOR, **common)
                )
                if f.city:
                    new.append(
                        facts.NewFact(cid, "city", f.city, confidence=CONFIDENCE, actor=ACTOR, **common)
                    )
            facts.add(db, owner_id, new)
        if answered:
            db.execute(
                update(Contact)
                .where(Contact.owner_id == owner_id, Contact.id.in_(list(answered)))
                .values(profile_looked_up_at=_now())
            )
        summary = dict(run.summary or {})
        summary.pop("snapshot_id", None)
        summary["found"] = int(summary.get("found", 0)) + len(located)
        summary["failed"] = int(summary.get("failed", 0)) + (
            len(batch) if failed_batch else len(answered) - collected
        )
        summary["records"] = int(summary.get("records", 0)) + records
        run.summary = summary
        run.processed += len(batch)
        run.updated += len(located)
        run.unknown += len(batch) - len(located)
        if run.processed >= run.total:
            run.status, run.finished_at = "completed", _now()
        return collected


def coverage(db: Session, owner_id: uuid.UUID) -> dict[str, Any]:
    looked_up = db.scalar(
        select(func.count()).where(Contact.owner_id == owner_id, Contact.profile_looked_up_at.is_not(None))
    )
    return {"contacts_looked_up": int(looked_up or 0), "profiles_ready": get_source() is not None}

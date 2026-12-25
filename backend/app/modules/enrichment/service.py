"""Enrichment: coverage numbers, country detection, and company research runs.

A research run works through its companies one batch per worker task, committing after each batch, so a stop,
a quota limit or a restart keeps everything already found. Starting a run again skips companies researched with
the current prompt unless you ask to redo them.
"""

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import ConflictError, UnprocessableError, not_found
from app.core.logging import get_logger
from app.core.tasks import enqueue_after_commit
from app.db.base import uuid7
from app.db.session import unit_of_work
from app.modules.assist.provider import AssistUnavailableError, get_provider
from app.modules.assist.search import get_search
from app.modules.contacts.models import Company, Contact
from app.modules.enrichment import company_facts, countries, research
from app.modules.enrichment.models import EnrichmentRun
from app.modules.usage import service as usage

log = get_logger(__name__)
TASK = "enrichment.research_companies"
ACTIVE = ("queued", "processing")
MAX_COMPANIES = 2000


def _now() -> datetime:
    return datetime.now(UTC)


# --- Coverage ----------------------------------------------------------------------------------------------------


def coverage(db: Session, owner_id: uuid.UUID) -> dict[str, Any]:
    def by_state(column: Any, field: str, model: Any) -> dict[str, int]:
        state = model.field_status[field].astext
        rows = db.execute(
            select(state, func.count()).where(model.owner_id == owner_id, column.is_not(None)).group_by(state)
        ).all()
        return {str(k or "unknown"): int(n) for k, n in rows}

    contacts = db.scalar(select(func.count()).where(Contact.owner_id == owner_id)) or 0
    with_country = (
        db.scalar(select(func.count()).where(Contact.owner_id == owner_id, Contact.country.is_not(None))) or 0
    )
    companies = db.scalar(select(func.count()).where(Company.owner_id == owner_id)) or 0
    people_at = (
        select(Contact.company_id, func.count().label("n"))
        .where(Contact.owner_id == owner_id, Contact.company_id.is_not(None))
        .group_by(Contact.company_id)
        .subquery()
    )

    def people_covered(column: Any) -> int:
        return int(
            db.scalar(
                select(func.coalesce(func.sum(people_at.c.n), 0))
                .select_from(people_at)
                .join(Company, Company.id == people_at.c.company_id)
                .where(column.is_not(None))
            )
            or 0
        )

    return {
        "contacts": int(contacts),
        "contacts_with_country": int(with_country),
        "country_by_status": by_state(Contact.country, "country", Contact),
        "companies": int(companies),
        "companies_researched": int(
            db.scalar(
                select(func.count()).where(Company.owner_id == owner_id, Company.researched_at.is_not(None))
            )
            or 0
        ),
        "companies_with_industry": int(
            db.scalar(select(func.count()).where(Company.owner_id == owner_id, Company.industry.is_not(None)))
            or 0
        ),
        "companies_with_hq_country": int(
            db.scalar(
                select(func.count()).where(Company.owner_id == owner_id, Company.hq_country.is_not(None))
            )
            or 0
        ),
        "people_with_company_industry": people_covered(Company.industry),
        "people_with_company_hq": people_covered(Company.hq_country),
        "industry_by_status": by_state(Company.industry, "industry", Company),
        "ai_ready": get_provider() is not None,
        "web_ready": get_search() is not None,
    }


def detect_countries(db: Session, owner_id: uuid.UUID) -> countries.DetectResult:
    return countries.detect(db, owner_id)


# --- Choosing companies ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Pick:
    company_ids: list[uuid.UUID]
    people: int


def pick(db: Session, owner_id: uuid.UUID, limit: int, min_people: int, redo: bool) -> Pick:
    """The companies most of your contacts work at, that can be researched and weren't yet (unless redo)."""
    n = func.count(Contact.id)
    q = (
        select(Company.id, Company.name, n)
        .join(Contact, Contact.company_id == Company.id)
        .where(Company.owner_id == owner_id, Contact.owner_id == owner_id)
        .group_by(Company.id, Company.name)
        .having(n >= min_people)
        .order_by(n.desc(), Company.name)
    )
    if not redo:
        q = q.where(Company.researched_at.is_(None))
    ids: list[uuid.UUID] = []
    people = 0
    for cid, name, count in db.execute(q):
        if not research.researchable(name):
            continue
        ids.append(cid)
        people += int(count)
        if len(ids) >= limit:
            break
    return Pick(ids, people)


def estimate(
    db: Session, owner_id: uuid.UUID, limit: int, min_people: int, use_web: bool, redo: bool
) -> dict[str, Any]:
    p = pick(db, owner_id, limit, min_people, redo)
    n = len(p.company_ids)
    return {
        "companies": n,
        "people": p.people,
        "model_calls": math.ceil(n / research.BATCH) + (n if use_web else 0),
        "searches": n if use_web else 0,
        "ai_ready": get_provider() is not None,
        "web_ready": get_search() is not None,
    }


# --- Runs --------------------------------------------------------------------------------------------------------


def get_run(db: Session, owner_id: uuid.UUID, run_id: uuid.UUID) -> EnrichmentRun:
    run = db.get(EnrichmentRun, run_id)
    if run is None or run.owner_id != owner_id:
        raise not_found()
    return run


def latest_run(db: Session, owner_id: uuid.UUID, kind: str = "company_research") -> EnrichmentRun | None:
    return db.scalars(
        select(EnrichmentRun)
        .where(EnrichmentRun.owner_id == owner_id, EnrichmentRun.kind == kind)
        .order_by(EnrichmentRun.created_at.desc())
    ).first()


def busy_run(db: Session, owner_id: uuid.UUID, kind: str) -> uuid.UUID | None:
    return db.scalar(
        select(EnrichmentRun.id).where(
            EnrichmentRun.owner_id == owner_id, EnrichmentRun.kind == kind, EnrichmentRun.status.in_(ACTIVE)
        )
    )


def start(
    db: Session, owner_id: uuid.UUID, *, limit: int, min_people: int, use_web: bool, redo: bool
) -> EnrichmentRun:
    if get_provider() is None:
        raise UnprocessableError(
            "enrichment.no_ai", "Company research needs the assistant's AI provider. Set it up in .env."
        )
    if use_web and get_search() is None:
        raise UnprocessableError("enrichment.no_web", "Checking on the web needs a Tavily key in .env.")
    busy = busy_run(db, owner_id, "company_research")
    if busy is not None:
        raise ConflictError(
            "enrichment.busy", "A research run is already going.", details={"run_id": str(busy)}
        )
    p = pick(db, owner_id, min(limit, MAX_COMPANIES), min_people, redo)
    if not p.company_ids:
        raise UnprocessableError("enrichment.nothing", "Every company that matches was researched already.")
    run = EnrichmentRun(
        id=uuid7(),
        owner_id=owner_id,
        use_web=use_web,
        item_ids=[str(c) for c in p.company_ids],
        total=len(p.company_ids),
        summary={"people": p.people, "min_people": min_people, "redo": redo},
    )
    db.add(run)
    db.flush()
    enqueue_after_commit(db, TASK, (str(run.id),))
    return run


def stop(db: Session, owner_id: uuid.UUID, run_id: uuid.UUID) -> EnrichmentRun:
    run = get_run(db, owner_id, run_id)
    if run.status in ACTIVE:
        run.status, run.finished_at = "stopped", _now()
        run.error_code, run.error_message = "enrichment.stopped", "You stopped this run."
    return run


def stop_all(db: Session, owner_id: uuid.UUID) -> None:
    """Stop every run of any kind that is waiting or going."""
    for run_id in db.scalars(
        select(EnrichmentRun.id).where(EnrichmentRun.owner_id == owner_id, EnrichmentRun.status.in_(ACTIVE))
    ).all():
        stop(db, owner_id, run_id)


def _record(owner_id: uuid.UUID, provider: Any, u: research.Usage, ok: bool = True) -> None:
    if u.model_calls:
        usage.record(
            owner_id,
            "enrichment",
            "model",
            provider.name,
            provider.model,
            u.input_tokens,
            u.output_tokens,
            ok,
        )
    for _ in range(u.searches):
        usage.record(owner_id, "enrichment", "search", "Tavily", None, 0, 0, ok)


MAX_WAIT_SECONDS = 120  # a per-minute limit: wait it out
MAX_WAITS = 40  # then stop, keeping what was found


class RateLimitedError(Exception):
    """The provider's per-minute limit was reached; run the batch again after `seconds`."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f"wait {seconds:.0f}s")
        self.seconds = seconds


def _wait_or_stop(run_id: uuid.UUID, exc: AssistUnavailableError) -> float | None:
    """Seconds to wait before retrying, or None when the run should stop."""
    wait = exc.details.get("retry_after") if exc.code == "assist.provider_quota" else None
    if not isinstance(wait, int | float) or wait > MAX_WAIT_SECONDS:
        return None
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is None:
            return None
        waits = int((run.summary or {}).get("waits", 0))
        if waits >= MAX_WAITS:
            return None
        run.summary = {**(run.summary or {}), "waits": waits + 1}
    return float(wait) + 1


def process_batch(run_id: uuid.UUID) -> bool:
    """Research the run's next batch. Returns True when there is more to do.

    Raises RateLimitedError when the provider asks for a short wait; the batch is then simply run again."""
    settings = get_settings()
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is None or run.status not in ACTIVE:
            return False
        if run.status == "queued":
            run.status, run.started_at = "processing", _now()
        owner_id = run.owner_id
        todo = [uuid.UUID(c) for c in run.item_ids[run.processed : run.processed + research.BATCH]]
        use_web = run.use_web
        if not todo:
            run.status, run.finished_at = "completed", _now()
            return False
    provider = get_provider()
    search = get_search() if use_web else None
    if provider is None or (use_web and search is None):
        _finish(
            run_id, "failed", "enrichment.no_ai", "The AI provider or the web search is no longer set up."
        )
        return False

    with unit_of_work() as db:
        names = dict(
            db.execute(
                select(Company.id, Company.name).where(Company.owner_id == owner_id, Company.id.in_(todo))
            )
            .tuples()
            .all()
        )
    order = [c for c in todo if c in names]
    found: list[company_facts.NewCompanyFact] = []
    calls = searches = 0
    try:
        answers, u = research.classify(provider, [names[c] for c in order])
        _record(owner_id, provider, u)
        calls += u.model_calls
        for i, cid in enumerate(order, start=1):
            if i in answers:
                found += research.facts_from(cid, answers[i], web=False, model=provider.model)
        if search is not None:
            for cid in order:
                research.pause(settings.enrichment_pause_seconds)
                answer, results, u = research.check_on_web(provider, search, names[cid])
                _record(owner_id, provider, u)
                calls += u.model_calls
                searches += u.searches
                if answer is not None:
                    found += research.facts_from(cid, answer, web=True, model=provider.model, results=results)
    except AssistUnavailableError as exc:
        _save(run_id, owner_id, [], found, calls, searches, processed=0)
        wait = _wait_or_stop(run_id, exc)
        if wait is not None:
            log.info("enrichment.rate_limited", run_id=str(run_id), seconds=wait)
            raise RateLimitedError(wait) from None
        log.warning("enrichment.provider_stopped", run_id=str(run_id), code=exc.code)
        _finish(run_id, "stopped", exc.code, exc.message)
        return False
    _save(run_id, owner_id, order, found, calls, searches, processed=len(todo))
    research.pause(settings.enrichment_pause_seconds)
    return True


def _save(
    run_id: uuid.UUID,
    owner_id: uuid.UUID,
    done: list[uuid.UUID],
    found: list[company_facts.NewCompanyFact],
    calls: int,
    searches: int,
    *,
    processed: int,
) -> None:
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is None:
            return
        added = company_facts.add(db, owner_id, found)
        if done:
            for c in db.scalars(select(Company).where(Company.owner_id == owner_id, Company.id.in_(done))):
                c.researched_at = _now()
        with_answer = {f.company_id for f in found}
        run.processed += processed
        run.updated += len(with_answer & set(done)) if done else 0
        run.unknown += len(set(done) - with_answer)
        run.model_calls += calls
        run.searches += searches
        run.summary = {
            **(run.summary or {}),
            "facts_added": int((run.summary or {}).get("facts_added", 0)) + added,
        }
        if run.status in ACTIVE and run.processed >= run.total:
            run.status, run.finished_at = "completed", _now()


def _finish(run_id: uuid.UUID, status: str, code: str | None, message: str | None) -> None:
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is not None and run.status in ACTIVE:
            run.status, run.finished_at, run.error_code, run.error_message = status, _now(), code, message

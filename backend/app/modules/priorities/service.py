"""Daily objectives, versioned scoring models, and the two-stage recommendation.

Stage 1 (candidates): one SQL query narrows your contacts to those plausibly relevant to the objective (role
category, seniority, title words, conversation history), and leaves out anyone marked do-not-contact or not
interested. Country never removes anyone here: unknown country is common and is not a mismatch.
Stage 2 (ranking): engine.score() scores each candidate with the objective's current model. A contact whose
inputs (data, weights, preferences) haven't changed keeps its stored score; otherwise a new current score is
written and the old one stays as history.
"""

import uuid
from dataclasses import asdict
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import and_, false, func, insert, or_, select, text, update
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError, not_found
from app.modules.connections.filters import escape_like
from app.modules.connections.models import Connection
from app.modules.contacts.models import Company, Contact
from app.modules.people.models import Person
from app.modules.priorities import engine
from app.modules.priorities.models import ContactScore, DailyObjective, ScoreRun, ScoringModel
from app.modules.priorities.objectives import BY_KEY, DIMENSIONS, Objective


def _now() -> datetime:
    return datetime.now(UTC)


def objective(key: str) -> Objective:
    o = BY_KEY.get(key)
    if o is None:
        raise UnprocessableError("priorities.unknown_objective", f"Unknown objective: {key}.")
    return o


# --- Scoring models -------------------------------------------------------------------------------------------


def models_for(db: Session, owner_id: uuid.UUID, key: str) -> list[ScoringModel]:
    return list(
        db.scalars(
            select(ScoringModel)
            .where(ScoringModel.owner_id == owner_id, ScoringModel.objective_key == key)
            .order_by(ScoringModel.version.desc())
        )
    )


def current_model(db: Session, owner_id: uuid.UUID, key: str) -> ScoringModel:
    """The latest version of an objective's model; version 1 (the built-in weights) on first use."""
    o = objective(key)
    m = db.scalars(
        select(ScoringModel)
        .where(ScoringModel.owner_id == owner_id, ScoringModel.objective_key == key)
        .order_by(ScoringModel.version.desc())
        .limit(1)
    ).first()
    if m is None:
        m = ScoringModel(
            owner_id=owner_id, objective_key=key, version=1, weights=o.weights, note="Built-in weights"
        )
        db.add(m)
        db.flush()
    return m


def validate_weights(weights: dict[str, Any]) -> dict[str, Any]:
    dims = weights.get("dimensions")
    if not isinstance(dims, dict) or set(dims) != set(DIMENSIONS):
        raise UnprocessableError(
            "priorities.weights", f"Weights need exactly these dimensions: {', '.join(DIMENSIONS)}."
        )
    if (
        any(not isinstance(v, int | float) or v < 0 for v in dims.values())
        or abs(sum(dims.values()) - 1) > 0.001
    ):
        raise UnprocessableError("priorities.weights", "Dimension weights must be 0 or more and add up to 1.")
    for part in ("categories", "seniority"):
        table = weights.get(part)
        if not isinstance(table, dict) or any(
            not isinstance(v, int) or not 0 <= v <= 100 for v in table.values()
        ):
            raise UnprocessableError(
                "priorities.weights", f"'{part}' must map names to points from 0 to 100."
            )
    for kw in weights.get("keywords", []):
        if not {"pattern", "points", "label"} <= set(kw) or not -100 <= int(kw["points"]) <= 100:
            raise UnprocessableError(
                "priorities.weights", "Each keyword needs a pattern, a label and points from -100 to 100."
            )
    if not isinstance(weights.get("candidates"), dict):
        raise UnprocessableError("priorities.weights", "Weights need a 'candidates' section.")
    return weights


def new_version(
    db: Session, owner_id: uuid.UUID, key: str, weights: dict[str, Any], note: str | None
) -> ScoringModel:
    """Store new weights as the next version. Existing versions, and scores made with them, never change."""
    latest = current_model(db, owner_id, key)
    m = ScoringModel(
        owner_id=owner_id,
        objective_key=key,
        version=latest.version + 1,
        weights=validate_weights(weights),
        note=note,
    )
    db.add(m)
    db.commit()
    return m


# --- Daily objectives -----------------------------------------------------------------------------------------


def get_day(db: Session, owner_id: uuid.UUID, day: date) -> DailyObjective | None:
    return db.scalars(
        select(DailyObjective).where(DailyObjective.owner_id == owner_id, DailyObjective.for_date == day)
    ).first()


def latest_day(db: Session, owner_id: uuid.UUID) -> DailyObjective | None:
    return db.scalars(
        select(DailyObjective)
        .where(DailyObjective.owner_id == owner_id)
        .order_by(DailyObjective.for_date.desc())
        .limit(1)
    ).first()


def set_day(db: Session, owner_id: uuid.UUID, day: date, values: dict[str, Any]) -> DailyObjective:
    objective(values["primary_objective"])
    if values.get("secondary_objective"):
        objective(values["secondary_objective"])
        if values["secondary_objective"] == values["primary_objective"]:
            raise UnprocessableError(
                "priorities.same_objective", "Pick a different secondary objective, or none."
            )
    row = get_day(db, owner_id, day)
    if row is None:
        row = DailyObjective(owner_id=owner_id, for_date=day)
        db.add(row)
    for k, v in values.items():
        setattr(row, k, v)
    db.commit()
    return row


def preferences(day: DailyObjective | None) -> engine.Preferences:
    if day is None:
        return engine.Preferences()
    return engine.Preferences(
        countries=tuple(day.countries),
        industries=tuple(day.industries),
        work_arrangement=day.work_arrangement,
        company_types=tuple(day.company_types),
    )


# --- Stage 1: candidates --------------------------------------------------------------------------------------


def _suggestable() -> Any:
    """Not someone you marked as off limits, and not someone who never answered you (engine.never_answered)."""
    status = func.coalesce(Person.status, "not_contacted")
    return and_(
        status.not_in(engine.EXCLUDED_STATUSES),
        or_(Contact.messages_received > 0, and_(Contact.messages_sent == 0, status != "contacted")),
    )


def _candidate_rows(db: Session, owner_id: uuid.UUID, weights: dict[str, Any]) -> list[Any]:
    c = weights.get("candidates", {})
    talked = (Contact.messages_sent + Contact.messages_received) > 0
    any_of = []
    if c.get("categories"):
        any_of.append(Connection.categories.overlap(c["categories"]))
    if c.get("seniority"):
        any_of.append(Connection.seniority.in_(c["seniority"]))
    if c.get("position_pattern"):
        any_of.append(Contact.position.op("~*")(c["position_pattern"]))
    conditions = [Contact.owner_id == owner_id]
    if any_of:
        conditions.append(or_(*any_of))
    if c.get("require_conversation"):
        conditions.append(talked)
    if c.get("require_no_conversation"):
        conditions.append(~talked)
    conditions.append(_suggestable())
    stmt = (
        select(
            Contact.id,
            Contact.position,
            Contact.company_name,
            Contact.country,
            Contact.email,
            Contact.connected_on,
            Contact.messages_sent,
            Contact.messages_received,
            Contact.last_message_at,
            Contact.last_reply_at,
            Contact.field_status,
            Connection.categories,
            Connection.seniority,
            Person.status,
            Company.industry,
            Company.hq_country,
            Company.size_band,
        )
        .outerjoin(Connection, Connection.id == Contact.latest_connection_id)
        .outerjoin(Person, Person.contact_id == Contact.id)
        .outerjoin(Company, Company.id == Contact.company_id)
        .where(and_(*conditions))
    )
    return list(db.execute(stmt))


def _signals(r: Any) -> engine.Signals:
    return engine.Signals(
        position=r.position,
        company_name=r.company_name,
        country=r.country,
        email=r.email,
        categories=tuple(r.categories or ()),
        seniority=r.seniority or "unknown",
        connected_on=r.connected_on,
        messages_sent=r.messages_sent or 0,
        messages_received=r.messages_received or 0,
        last_message_at=r.last_message_at,
        last_reply_at=r.last_reply_at,
        status=r.status,
        company_industry=r.industry,
        company_hq_country=r.hq_country,
        company_size_band=r.size_band,
        field_status=dict(r.field_status or {}),
    )


# --- Stage 2: ranking -----------------------------------------------------------------------------------------


def run(db: Session, owner_id: uuid.UUID, key: str, day: DailyObjective | None, today: date) -> ScoreRun:
    """Score every candidate for one objective. Only contacts whose inputs changed get a new score row."""
    # One scoring pass per owner at a time, so two runs can't both write a "current" score.
    db.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"priorities:{owner_id}"})
    started = _now()
    model = current_model(db, owner_id, key)
    o = objective(key)
    prefs = preferences(day)
    rows = _candidate_rows(db, owner_id, model.weights)
    # Current scores for this objective under any version of its model: a new version replaces them all.
    versions = select(ScoringModel.id).where(
        ScoringModel.owner_id == owner_id, ScoringModel.objective_key == key
    )
    current = {
        cid: h
        for cid, h in db.execute(
            select(ContactScore.contact_id, ContactScore.inputs_hash).where(
                ContactScore.model_id.in_(versions), ContactScore.is_current
            )
        )
    }
    run_row = ScoreRun(
        owner_id=owner_id,
        model_id=model.id,
        daily_objective_id=day.id if day else None,
        engine_version=engine.ENGINE_VERSION,
        preferences=asdict(prefs),
        started_at=started,
        finished_at=started,
    )
    db.add(run_row)
    db.flush()

    candidate_ids: set[uuid.UUID] = set()
    changed: list[uuid.UUID] = []
    new_rows: list[dict[str, Any]] = []
    for r in rows:
        candidate_ids.add(r.id)
        s = _signals(r)
        h = engine.inputs_hash(model.weights, prefs, s, today)
        if current.get(r.id) == h:
            continue
        res = engine.score(model.weights, prefs, s, today, o.label)
        if r.id in current:
            changed.append(r.id)
        new_rows.append(
            {
                "id": uuid.uuid4(),
                "owner_id": owner_id,
                "contact_id": r.id,
                "model_id": model.id,
                "run_id": run_row.id,
                "score": res.score,
                "dimensions": res.dimensions,
                "factors": res.factors_json(),
                "missing": res.missing,
                "confidence": res.confidence,
                "recommended_action": res.recommended_action,
                "inputs_hash": res.inputs_hash,
                "is_current": True,
                "computed_at": started,
            }
        )
    # Retire the scores being replaced, and those of contacts that are no longer candidates.
    dropped = [cid for cid in current if cid not in candidate_ids]
    retire = changed + dropped
    for i in range(0, len(retire), 1000):
        db.execute(
            update(ContactScore)
            .where(
                ContactScore.model_id.in_(versions),
                ContactScore.is_current,
                ContactScore.contact_id.in_(retire[i : i + 1000]),
            )
            .values(is_current=False)
        )
    for i in range(0, len(new_rows), 1000):
        db.execute(insert(ContactScore), new_rows[i : i + 1000])

    run_row.candidates = len(candidate_ids)
    run_row.rescored = len(new_rows)
    run_row.unchanged = len(candidate_ids) - len(new_rows)
    run_row.dropped = len(dropped)
    run_row.finished_at = _now()
    db.commit()
    return run_row


def run_day(db: Session, owner_id: uuid.UUID, day: DailyObjective, today: date) -> list[ScoreRun]:
    runs = [run(db, owner_id, day.primary_objective, day, today)]
    if day.secondary_objective:
        runs.append(run(db, owner_id, day.secondary_objective, day, today))
    return runs


def last_run(db: Session, owner_id: uuid.UUID, key: str) -> ScoreRun | None:
    return db.scalars(
        select(ScoreRun)
        .join(ScoringModel, ScoringModel.id == ScoreRun.model_id)
        .where(ScoreRun.owner_id == owner_id, ScoringModel.objective_key == key)
        .order_by(ScoreRun.started_at.desc())
        .limit(1)
    ).first()


# --- Reading rankings and scores ------------------------------------------------------------------------------

RANKING_SORTS = {"score", "fit", "opportunity", "relationship", "evidence", "name", "last_message"}


def ranking(
    db: Session,
    owner_id: uuid.UUID,
    key: str,
    *,
    confidence: str | None = None,
    missing: str | None = None,
    has_missing: bool | None = None,
    min_score: int | None = None,
    q: str | None = None,
    countries: tuple[str, ...] = (),
    unknown_country: bool = False,
    sort: str = "score",
    descending: bool = True,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[tuple[ContactScore, Contact, str | None]], int, ScoringModel | None]:
    """The current ranking. With countries, only people who live in one of them (exact standard names); people
    whose country isn't known are left out unless unknown_country asks for them too. Their company's headquarters
    never counts as where they live."""
    objective(key)
    model_ids = select(ScoringModel.id).where(
        ScoringModel.owner_id == owner_id, ScoringModel.objective_key == key
    )
    conditions = [
        ContactScore.owner_id == owner_id,
        ContactScore.is_current,
        ContactScore.model_id.in_(model_ids),
    ]
    if confidence:
        conditions.append(ContactScore.confidence == confidence)
    if missing:
        conditions.append(ContactScore.missing.contains([missing]))
    if has_missing is True:
        conditions.append(func.cardinality(ContactScore.missing) > 0)
    elif has_missing is False:
        conditions.append(func.cardinality(ContactScore.missing) == 0)
    if min_score is not None:
        conditions.append(ContactScore.score >= min_score)
    if q:
        conditions.append(Contact.search_text.like(f"%{escape_like(q.strip().lower())}%", escape="\\"))
    if countries:
        in_place = Contact.country.in_(countries)
        conditions.append(or_(in_place, Contact.country.is_(None)) if unknown_country else in_place)
    # Someone may have been marked do-not-contact, or messaged, since the scores were made: check again.
    conditions.append(_suggestable())
    base = (
        select(ContactScore, Contact, Person.status)
        .join(Contact, Contact.id == ContactScore.contact_id)
        .outerjoin(Person, Person.contact_id == Contact.id)
        .where(*conditions)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    if sort in DIMENSIONS:
        col: Any = ContactScore.dimensions[sort].as_integer()
    elif sort == "name":
        col = Contact.full_name
    elif sort == "last_message":
        col = Contact.last_message_at
    else:
        col = ContactScore.score
    order = col.desc().nulls_last() if descending else col.asc().nulls_last()
    # Ties: the stronger relationship first, then the more recent connection; the id keeps pages stable.
    tiebreak = (
        ContactScore.score.desc(),
        ContactScore.dimensions["relationship"].as_integer().desc(),
        Contact.connected_on.desc().nulls_last(),
        Contact.id,
    )
    rows = db.execute(base.order_by(order, *tiebreak).offset(offset).limit(limit)).all()
    model = db.scalars(
        select(ScoringModel)
        .where(ScoringModel.owner_id == owner_id, ScoringModel.objective_key == key)
        .order_by(ScoringModel.version.desc())
        .limit(1)
    ).first()
    return [(r[0], r[1], r[2]) for r in rows], total, model


def missing_summary(db: Session, owner_id: uuid.UUID, key: str) -> dict[str, int]:
    """For an objective's current scores: how many candidates lack each piece of information."""
    model_ids = select(ScoringModel.id).where(
        ScoringModel.owner_id == owner_id, ScoringModel.objective_key == key
    )
    field = func.unnest(ContactScore.missing).label("field")
    sub = (
        select(field)
        .where(
            ContactScore.owner_id == owner_id, ContactScore.is_current, ContactScore.model_id.in_(model_ids)
        )
        .subquery()
    )
    return {f: n for f, n in db.execute(select(sub.c.field, func.count()).group_by(sub.c.field))}


def contact_scores(
    db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID, history: int = 20
) -> tuple[list[tuple[ContactScore, ScoringModel]], list[tuple[ContactScore, ScoringModel]]]:
    if db.scalar(select(Contact.id).where(Contact.id == contact_id, Contact.owner_id == owner_id)) is None:
        raise not_found()
    base = (
        select(ContactScore, ScoringModel)
        .join(ScoringModel, ScoringModel.id == ContactScore.model_id)
        .where(ContactScore.owner_id == owner_id, ContactScore.contact_id == contact_id)
    )
    current = db.execute(base.where(ContactScore.is_current).order_by(ContactScore.score.desc())).all()
    past = db.execute(
        base.where(ContactScore.is_current.is_(false()))
        .order_by(ContactScore.computed_at.desc())
        .limit(history)
    ).all()
    return [(r[0], r[1]) for r in current], [(r[0], r[1]) for r in past]

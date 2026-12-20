"""Daily priorities: today's objective, scoring runs, explained rankings and per-contact scores (Phase 8)."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.core.pagination import PageParams, page_params
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.contacts import service as contacts_service
from app.modules.priorities import evaluation, service
from app.modules.priorities.models import ScoringModel
from app.modules.priorities.objectives import OBJECTIVES
from app.modules.priorities.schemas import (
    ContactScoresOut,
    DayIn,
    DayOut,
    EvaluationOut,
    FeedbackIn,
    ModelIn,
    ModelOut,
    ObjectiveKey,
    ObjectiveOut,
    RankedContact,
    RankingOut,
    RunIn,
    RunOut,
    ScoreOut,
    TodayOut,
)

router = APIRouter(prefix="/api/v1", tags=["priorities"])

Sort = Literal["score", "fit", "opportunity", "relationship", "evidence", "name", "last_message"]


@router.get("/priorities/objectives", response_model=list[ObjectiveOut])
def list_objectives(
    user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[ObjectiveOut]:
    """The objectives you can pick, with the version of your model for each (none until first used)."""
    out = []
    for o in OBJECTIVES:
        models = service.models_for(db, user.id, o.key)
        last = service.last_run(db, user.id, o.key)
        out.append(
            ObjectiveOut.build(o, models[0].version if models else None, last.finished_at if last else None)
        )
    return out


@router.get("/priorities/day", response_model=TodayOut)
def get_day(
    on: date = Query(..., alias="date", description="Your local date."),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> TodayOut:
    day = service.get_day(db, user.id, on)
    previous = None if day else service.latest_day(db, user.id)
    return TodayOut(
        date=on,
        objective=DayOut.build(day) if day else None,
        previous=DayOut.build(previous) if previous else None,
    )


@router.put("/priorities/day", response_model=DayOut)
def set_day(
    body: DayIn,
    on: date = Query(..., alias="date", description="Your local date."),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> DayOut:
    return DayOut.build(service.set_day(db, user.id, on, body.model_dump()))


@router.post("/priorities/runs", response_model=list[RunOut])
def run_day(
    body: RunIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[RunOut]:
    """Score your contacts for the day's primary (and secondary) objective. Runs in the request: deterministic
    Python over one SQL query, a few seconds at most; unchanged contacts are skipped."""
    day = service.get_day(db, user.id, body.date)
    if day is None:
        raise UnprocessableError("priorities.no_objective", "Set an objective for this day first.")
    runs = service.run_day(db, user.id, day, body.date)
    return [RunOut.build(r, db.get(ScoringModel, r.model_id)) for r in runs]  # type: ignore[arg-type]


@router.get("/priorities/ranking", response_model=RankingOut)
def ranking(
    objective: ObjectiveKey,
    confidence: Literal["low", "medium", "high"] | None = None,
    missing: str | None = Query(None, max_length=40),
    has_missing: bool | None = None,
    min_score: int | None = Query(None, ge=0, le=100),
    q: str | None = Query(None, max_length=200),
    country: list[str] = Query(
        [],
        max_length=50,
        description="Only people who live in these countries (standard names or ISO codes).",
    ),
    unknown_country: bool = Query(False, description="With country: also people whose country isn't known."),
    sort: Sort = "score",
    order: Literal["asc", "desc"] = "desc",
    page: PageParams = Depends(page_params(25)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> RankingOut:
    rows, total, model = service.ranking(
        db,
        user.id,
        objective,
        confidence=confidence,
        missing=missing,
        has_missing=has_missing,
        min_score=min_score,
        q=q,
        countries=contacts_service.country_names(country),
        unknown_country=unknown_country,
        sort=sort,
        descending=order == "desc",
        offset=page.offset,
        limit=page.page_size,
    )
    models = {m.id: m for m in db.scalars(select(ScoringModel).where(ScoringModel.owner_id == user.id))}
    last = service.last_run(db, user.id, objective)
    judged = evaluation.labels_for(db, user.id, objective, [c.id for _s, c, _st in rows])
    return RankingOut(
        objective_key=objective,
        model_version=model.version if model else None,
        last_run=RunOut.build(last, models[last.model_id]) if last else None,
        missing_counts=service.missing_summary(db, user.id, objective),
        items=[
            RankedContact(
                contact_id=c.id,
                full_name=c.full_name,
                position=c.position,
                company_name=c.company_name,
                country=c.country,
                profile_url=c.profile_url,
                email=c.email,
                status=status,
                messages_sent=c.messages_sent,
                messages_received=c.messages_received,
                last_message_at=c.last_message_at,
                score=ScoreOut.build(s, models[s.model_id]),
                feedback=judged.get(c.id),
            )
            for s, c, status in rows
        ],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


@router.put("/priorities/feedback/{objective}/{contact_id}", status_code=204)
def set_feedback(
    objective: ObjectiveKey,
    contact_id: uuid.UUID,
    body: FeedbackIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    """Your judgment of a suggestion: worth contacting for this objective, or not. Used only to measure rankings."""
    evaluation.judge(db, user.id, objective, contact_id, body.label)
    return Response(status_code=204)


@router.get("/priorities/evaluation/{objective}", response_model=EvaluationOut)
def evaluate(
    objective: ObjectiveKey, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> EvaluationOut:
    return EvaluationOut(**evaluation.evaluate(db, user.id, objective))


@router.get("/contacts/{contact_id}/scores", response_model=ContactScoresOut)
def contact_scores(
    contact_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ContactScoresOut:
    current, history = service.contact_scores(db, user.id, contact_id)
    return ContactScoresOut(
        current=[ScoreOut.build(s, m) for s, m in current], history=[ScoreOut.build(s, m) for s, m in history]
    )


@router.get("/priorities/models/{objective}", response_model=list[ModelOut])
def list_models(
    objective: ObjectiveKey, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[ModelOut]:
    """Every version of your model for an objective, newest first (version 1 is created on first use)."""
    service.current_model(db, user.id, objective)
    db.commit()
    return [ModelOut.build(m) for m in service.models_for(db, user.id, objective)]


@router.post("/priorities/models/{objective}", response_model=ModelOut, status_code=201)
def new_model_version(
    objective: ObjectiveKey,
    body: ModelIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ModelOut:
    """Save new weights as the next version. Earlier versions, and the scores they produced, are kept as they are."""
    return ModelOut.build(service.new_version(db, user.id, objective, body.weights, body.note))

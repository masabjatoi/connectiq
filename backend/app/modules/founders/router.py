"""Founder intelligence: directory, research, ideas, collaboration pipeline and the week's plan.

No route calls a model or the web while a page loads: research runs in the background, only when you start it.
"""

import uuid
from dataclasses import asdict
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.pagination import Page, PageParams, Sort, page_params, sort_params
from app.db.session import get_session
from app.modules.assist.provider import get_provider
from app.modules.assist.search import get_search
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.enrichment import service as runs
from app.modules.enrichment.router import RunOut
from app.modules.founders import agent, places, scoring, service
from app.modules.founders import models as m
from app.modules.founders.schemas import (
    ActivityItem,
    CompanyStage,
    DiscoverIn,
    DraftOut,
    EngagementIn,
    FindingIn,
    FounderDetail,
    FounderIn,
    FounderOptions,
    FounderOut,
    FounderUpdate,
    IdeaIn,
    IdeaKind,
    OptionOut,
    Plan,
    ResearchEstimate,
    ResearchIn,
    ResearchStatus,
    Role,
    Segment,
    SettingsIO,
    Stage,
    Status,
    Summary,
    SyncOut,
    VentureType,
    Weekly,
)

router = APIRouter(prefix="/api/v1/founders", tags=["founders"])

Today = Query(..., alias="today", description="Your local date.")


def _options(pairs: Any) -> list[OptionOut]:
    return [OptionOut(key=str(k), label=v) for k, v in pairs]


@router.get("/options", response_model=FounderOptions)
def options(user: User = Depends(current_user), db: Session = Depends(get_session)) -> FounderOptions:
    countries, cities, industries = service.distinct_values(db, user.id)
    return FounderOptions(
        statuses=_options(m.STATUSES),
        roles=_options(m.ROLES),
        segments=_options(places.SEGMENTS),
        research_statuses=_options(m.RESEARCH_STATUSES),
        pipeline=_options(m.PIPELINE),
        company_stages=_options(m.COMPANY_STAGES),
        venture_types=_options(m.VENTURE_TYPES),
        business_models=_options(m.BUSINESS_MODELS),
        topics=_options(m.TOPICS),
        source_types=_options(m.SOURCE_TYPES),
        idea_kinds=_options(m.IDEA_KINDS),
        idea_statuses=_options(m.IDEA_STATUSES),
        strategies=_options(m.STRATEGIES),
        tiers=_options(scoring.TIERS.items()),
        countries=countries,
        cities=cities,
        industries=industries,
    )


@router.get("", response_model=Page[FounderOut])
def list_founders(
    q: str | None = Query(None, max_length=200),
    segment: Segment | None = None,
    country: str | None = Query(None, max_length=80),
    city: str | None = Query(None, max_length=80),
    industry: str | None = Query(None, max_length=100),
    company_stage: CompanyStage | None = None,
    venture_type: VentureType | None = None,
    connected: bool | None = None,
    reached: bool | None = None,
    founder_status: Status | None = None,
    role: Role | None = None,
    idea_kind: IdeaKind | None = None,
    tier: int | None = Query(None, ge=1, le=4),
    research_status: ResearchStatus | None = None,
    stage: Stage | None = None,
    contact_id: uuid.UUID | None = None,
    include_off_limits: bool = False,
    pg: PageParams = Depends(page_params(25)),
    sort: Sort = Depends(sort_params(*service.SORTS)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Page[FounderOut]:
    filters = service.Filters(
        q=q,
        segment=segment,
        country=country,
        city=city,
        industry=industry,
        company_stage=company_stage,
        venture_type=venture_type,
        connected=connected,
        reached=reached,
        status=founder_status,
        role=role,
        idea_kind=idea_kind,
        tier=tier,
        research_status=research_status,
        stage=stage,
        contact_id=contact_id,
        include_off_limits=include_off_limits,
    )
    items, total = service.list_founders(db, user.id, filters, sort, pg)
    return Page(items=items, total=total, page=pg.page, page_size=pg.page_size)


@router.post("", response_model=FounderDetail, status_code=status.HTTP_201_CREATED)
def add(
    body: FounderIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> FounderDetail:
    return service.detail(db, user.id, service.add(db, user.id, body).id)


@router.get("/summary", response_model=Summary)
def summary(
    today: date = Today, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Summary:
    return Summary(**service.summary(db, user.id, today))


@router.post("/sync", response_model=SyncOut)
def sync(user: User = Depends(current_user), db: Session = Depends(get_session)) -> SyncOut:
    return SyncOut(**asdict(service.sync(db, user.id)))


@router.get("/weekly", response_model=Weekly)
def weekly(
    today: date = Today,
    hours: int | None = Query(None, ge=1, le=60),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Weekly:
    return service.weekly(db, user.id, today, hours)


@router.get("/activity", response_model=list[ActivityItem])
def activity(user: User = Depends(current_user), db: Session = Depends(get_session)) -> list[ActivityItem]:
    return [
        ActivityItem(**h.model_dump(), founder_id=fid, name=name)
        for h, fid, name in service.activity(db, user.id)
    ]


@router.get("/compare", response_model=list[FounderDetail])
def compare(
    ids: list[uuid.UUID] = Query(min_length=2, max_length=4),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> list[FounderDetail]:
    return [service.detail(db, user.id, i) for i in dict.fromkeys(ids)]


@router.get("/settings", response_model=SettingsIO)
def get_settings(user: User = Depends(current_user), db: Session = Depends(get_session)) -> SettingsIO:
    return service.settings(db, user.id)


@router.put("/settings", response_model=SettingsIO)
def save_settings(
    body: SettingsIO, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> SettingsIO:
    return service.save_settings(db, user.id, body)


# --- Background research ---------------------------------------------------------------------------------------------


def _picked(db: Session, owner_id: uuid.UUID, body: ResearchIn) -> list[uuid.UUID]:
    return agent.pick(
        db,
        owner_id,
        founder_ids=body.founder_ids,
        segment=body.segment,
        limit=body.limit,
        mode=body.mode,
        redo=body.redo,
    )


@router.post("/research/estimate", response_model=ResearchEstimate)
def estimate(
    body: ResearchIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ResearchEstimate:
    """What a research run would do and use. Starts nothing."""
    n = len(_picked(db, user.id, body))
    web = body.mode == "research"
    return ResearchEstimate(
        founders=n,
        searches=n * (agent.SEARCHES + agent.READS) if web else 0,
        model_calls=n * (2 if web else 1),
        ai_ready=get_provider() is not None,
        web_ready=get_search() is not None,
    )


@router.post("/research", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
def research(
    body: ResearchIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> RunOut:
    return RunOut.build(agent.start(db, user.id, _picked(db, user.id, body), mode=body.mode))


@router.post("/discover", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
def discover(
    body: DiscoverIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> RunOut:
    """Look for startup founders outside your network in one place."""
    return RunOut.build(agent.start_finding(db, user.id, body.place, body.sector))


@router.get("/runs", response_model=list[RunOut])
def latest_runs(user: User = Depends(current_user), db: Session = Depends(get_session)) -> list[RunOut]:
    """The latest research run and the latest startup search. Stop one with /enrichment/runs/{id}/stop."""
    found = [runs.latest_run(db, user.id, kind) for kind in (agent.KIND, agent.FIND_KIND)]
    out = [RunOut.build(r) for r in found if r is not None]
    for r in out:
        r.summary = {k: v for k, v in r.summary.items() if k != "pages"}
    return out


# --- One founder -----------------------------------------------------------------------------------------------------


@router.get("/{founder_id}", response_model=FounderDetail)
def get_one(
    founder_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> FounderDetail:
    return service.detail(db, user.id, founder_id)


@router.patch("/{founder_id}", response_model=FounderDetail)
def update(
    founder_id: uuid.UUID,
    body: FounderUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.update(db, user.id, founder_id, body)
    return service.detail(db, user.id, founder_id)


@router.delete("/{founder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(
    founder_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> None:
    service.delete(db, user.id, founder_id)


@router.post("/{founder_id}/findings", response_model=FounderDetail, status_code=status.HTTP_201_CREATED)
def add_finding(
    founder_id: uuid.UUID,
    body: FindingIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.save_finding(db, user.id, founder_id, body)
    return service.detail(db, user.id, founder_id)


@router.put("/{founder_id}/findings/{finding_id}", response_model=FounderDetail)
def replace_finding(
    founder_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: FindingIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.replace_finding(db, user.id, founder_id, finding_id, body)
    return service.detail(db, user.id, founder_id)


@router.delete("/{founder_id}/findings/{finding_id}", response_model=FounderDetail)
def remove_finding(
    founder_id: uuid.UUID,
    finding_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.remove_finding(db, user.id, founder_id, finding_id)
    return service.detail(db, user.id, founder_id)


@router.post("/{founder_id}/ideas", response_model=FounderDetail, status_code=status.HTTP_201_CREATED)
def add_idea(
    founder_id: uuid.UUID,
    body: IdeaIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.save_idea(db, user.id, founder_id, body)
    return service.detail(db, user.id, founder_id)


@router.put("/{founder_id}/ideas/{idea_id}", response_model=FounderDetail)
def edit_idea(
    founder_id: uuid.UUID,
    idea_id: uuid.UUID,
    body: IdeaIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.save_idea(db, user.id, founder_id, body, idea_id)
    return service.detail(db, user.id, founder_id)


@router.delete("/{founder_id}/ideas/{idea_id}", response_model=FounderDetail)
def remove_idea(
    founder_id: uuid.UUID,
    idea_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.remove_idea(db, user.id, founder_id, idea_id)
    return service.detail(db, user.id, founder_id)


@router.put("/{founder_id}/plan", response_model=FounderDetail)
def save_plan(
    founder_id: uuid.UUID, body: Plan, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> FounderDetail:
    service.save_plan(db, user.id, founder_id, body)
    return service.detail(db, user.id, founder_id)


@router.post("/{founder_id}/draft", response_model=DraftOut, status_code=status.HTTP_201_CREATED)
def make_draft(
    founder_id: uuid.UUID,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> DraftOut:
    """Turn the first message into an outreach draft for review. Sends nothing."""
    return DraftOut(outreach_id=service.make_draft(db, user.id, founder_id, today))


@router.post("/{founder_id}/engagements", response_model=FounderDetail, status_code=status.HTTP_201_CREATED)
def log_engagement(
    founder_id: uuid.UUID,
    body: EngagementIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> FounderDetail:
    service.log_engagement(db, user.id, founder_id, body)
    return service.detail(db, user.id, founder_id)

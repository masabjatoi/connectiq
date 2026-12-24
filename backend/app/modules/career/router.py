"""Opportunities and job applications, resume versions, saved posts and research (Phase 10)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, page_params
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.career import service
from app.modules.career.models import (
    ARRANGEMENTS,
    CLOSED,
    ITEM_KINDS,
    KINDS,
    METHODS,
    STAGE_OUTCOMES,
    STATUSES,
    SavedItem,
)
from app.modules.career.schemas import (
    CareerOptions,
    ItemIn,
    ItemOut,
    ItemPage,
    ItemUpdate,
    MediaRef,
    OpportunityIn,
    OpportunityOut,
    OpportunityPage,
    OpportunityUpdate,
    OptionOut,
    PostsStatus,
    ResumeIn,
    ResumeOut,
    ResumeUpdate,
    StageIn,
    StageOut,
    StageUpdate,
    opportunity_out,
)
from app.modules.enrichment import saved_posts

router = APIRouter(prefix="/api/v1", tags=["career"])

Today = Query(..., alias="today", description="Your local date.")


def _opts(pairs: tuple[tuple[str, str], ...]) -> list[OptionOut]:
    return [OptionOut(key=k, label=v) for k, v in pairs]


@router.get("/career/options", response_model=CareerOptions)
def options(user: User = Depends(current_user)) -> CareerOptions:
    return CareerOptions(
        kinds=_opts(KINDS),
        statuses=_opts(STATUSES),
        closed_statuses=list(CLOSED),
        methods=_opts(METHODS),
        arrangements=list(ARRANGEMENTS),
        stage_outcomes=list(STAGE_OUTCOMES),
        item_kinds=_opts(ITEM_KINDS),
    )


# --- Resumes ---


@router.get("/resumes", response_model=list[ResumeOut])
def list_resumes(user: User = Depends(current_user), db: Session = Depends(get_session)) -> list[ResumeOut]:
    return [ResumeOut.build(r, n) for r, n in service.resumes(db, user.id)]


@router.post("/resumes", response_model=ResumeOut, status_code=status.HTTP_201_CREATED)
def create_resume(
    body: ResumeIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ResumeOut:
    return ResumeOut.build(service.save_resume(db, user.id, body.model_dump()))


@router.patch("/resumes/{resume_id}", response_model=ResumeOut)
def update_resume(
    resume_id: uuid.UUID,
    body: ResumeUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ResumeOut:
    return ResumeOut.build(service.save_resume(db, user.id, body.model_dump(exclude_unset=True), resume_id))


@router.delete("/resumes/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(
    resume_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete_resume(db, user.id, resume_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Opportunities ---


def _full(db: Session, owner_id: uuid.UUID, opportunity_id: uuid.UUID, today: date) -> OpportunityOut:
    o = service.get_opportunity(db, owner_id, opportunity_id)
    return opportunity_out(
        o,
        today,
        service.names_for_opportunities(db, owner_id, [o]),
        service.stages(db, o.id),
        service.outreach_counts(db, owner_id, [o.id]).get(o.id, 0),
    )


@router.get("/opportunities", response_model=OpportunityPage)
def list_opportunities(
    today: date = Today,
    status_: str | None = Query(None, alias="status", max_length=40),
    kind: str | None = Query(None, max_length=40),
    q: str | None = Query(None, max_length=200),
    open_only: bool = False,
    applied: bool = False,
    company_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    resume_version_id: uuid.UUID | None = None,
    pg: PageParams = Depends(page_params(50)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OpportunityPage:
    f = service.OpportunityFilters(
        status_, kind, q, open_only, company_id, contact_id, resume_version_id, applied
    )
    rows, total = service.list_opportunities(db, user.id, f, pg.offset, pg.page_size)
    refs = service.names_for_opportunities(db, user.id, rows)
    counts = service.outreach_counts(db, user.id, [o.id for o in rows])
    return OpportunityPage(
        items=[opportunity_out(o, today, refs, None, counts.get(o.id, 0)) for o in rows],
        total=total,
        page=pg.page,
        page_size=pg.page_size,
        counts=service.status_counts(db, user.id),
    )


@router.post("/opportunities", response_model=OpportunityOut, status_code=status.HTTP_201_CREATED)
def create_opportunity(
    body: OpportunityIn,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OpportunityOut:
    o = service.save_opportunity(db, user.id, body.model_dump(exclude_unset=True), today)
    return _full(db, user.id, o.id, today)


@router.get("/opportunities/{opportunity_id}", response_model=OpportunityOut)
def get_opportunity(
    opportunity_id: uuid.UUID,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OpportunityOut:
    return _full(db, user.id, opportunity_id, today)


@router.patch("/opportunities/{opportunity_id}", response_model=OpportunityOut)
def update_opportunity(
    opportunity_id: uuid.UUID,
    body: OpportunityUpdate,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> OpportunityOut:
    service.save_opportunity(db, user.id, body.model_dump(exclude_unset=True), today, opportunity_id)
    return _full(db, user.id, opportunity_id, today)


@router.delete("/opportunities/{opportunity_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_opportunity(
    opportunity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete_opportunity(db, user.id, opportunity_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/opportunities/{opportunity_id}/stages", response_model=StageOut, status_code=status.HTTP_201_CREATED
)
def add_stage(
    opportunity_id: uuid.UUID,
    body: StageIn,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> StageOut:
    return StageOut.build(service.save_stage(db, user.id, opportunity_id, body.model_dump(), today))


@router.patch("/opportunities/{opportunity_id}/stages/{stage_id}", response_model=StageOut)
def update_stage(
    opportunity_id: uuid.UUID,
    stage_id: uuid.UUID,
    body: StageUpdate,
    today: date = Today,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> StageOut:
    return StageOut.build(
        service.save_stage(db, user.id, opportunity_id, body.model_dump(exclude_unset=True), today, stage_id)
    )


@router.delete("/opportunities/{opportunity_id}/stages/{stage_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_stage(
    opportunity_id: uuid.UUID,
    stage_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    service.delete_stage(db, user.id, opportunity_id, stage_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Saved items ---


def _items_out(db: Session, owner_id: uuid.UUID, rows: list[SavedItem]) -> list[ItemOut]:
    refs = service.names_for_items(db, owner_id, rows)
    media = {
        k: [MediaRef(id=id_, role=role) for id_, role in v] for k, v in service.media_for(db, rows).items()
    }
    return [ItemOut.build(i, refs, media) for i in rows]


@router.get("/saved-items/posts/status", response_model=PostsStatus)
def posts_status(user: User = Depends(current_user), db: Session = Depends(get_session)) -> PostsStatus:
    return PostsStatus(**saved_posts.status(db, user.id))


@router.post("/saved-items/posts/collect", response_model=PostsStatus, status_code=status.HTTP_201_CREATED)
def collect_posts(user: User = Depends(current_user), db: Session = Depends(get_session)) -> PostsStatus:
    """Fill in the text and pictures of every saved post not looked up yet. Only the links are sent."""
    saved_posts.start(db, user.id)
    return PostsStatus(**saved_posts.status(db, user.id))


@router.get("/saved-items/media/{media_id}", response_class=Response)
def item_media(
    media_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    m = service.get_media(db, user.id, media_id)
    # The type comes from the bytes themselves when stored, so this is always one of four plain picture types.
    return Response(
        m.content,
        media_type=m.content_type,
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


@router.get("/saved-items", response_model=ItemPage)
def list_items(
    kind: str | None = Query(None, max_length=40),
    q: str | None = Query(None, max_length=200),
    contact_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    unread: bool = False,
    hiring: bool = False,
    pg: PageParams = Depends(page_params(50)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ItemPage:
    f = service.ItemFilters(kind, q, contact_id, company_id, opportunity_id, unread, hiring)
    rows, total = service.list_items(db, user.id, f, pg.offset, pg.page_size)
    return ItemPage(items=_items_out(db, user.id, rows), total=total, page=pg.page, page_size=pg.page_size)


@router.post("/saved-items", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
def create_item(
    body: ItemIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ItemOut:
    it = service.save_item(db, user.id, body.model_dump(exclude_unset=True) | {"kind": body.kind})
    saved_posts.start_for_new(db, user.id, it)
    return _items_out(db, user.id, [it])[0]


@router.patch("/saved-items/{item_id}", response_model=ItemOut)
def update_item(
    item_id: uuid.UUID,
    body: ItemUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ItemOut:
    it = service.save_item(db, user.id, body.model_dump(exclude_unset=True), item_id)
    return _items_out(db, user.id, [it])[0]


@router.delete("/saved-items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete_item(db, user.id, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

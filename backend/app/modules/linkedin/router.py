"""LinkedIn integration: connect through OAuth, see its health, and publish approved posts."""

import uuid
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.pagination import PageParams, page_params, paginate
from app.core.redis import get_redis
from app.db.session import get_session
from app.modules.auth import service as auth
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.content.models import ContentPost
from app.modules.linkedin import publishing, service
from app.modules.linkedin.client import LinkedInError
from app.modules.linkedin.models import PUBLICATION_STATUS_KEYS, LinkedInPublication
from app.modules.linkedin.schemas import (
    CheckIn,
    ConnectOut,
    HealthOut,
    PublicationEventOut,
    PublicationOut,
    PublicationPage,
    ScheduleIn,
)

router = APIRouter(prefix="/api/v1", tags=["linkedin"])
log = get_logger(__name__)
Status = Literal[PUBLICATION_STATUS_KEYS]  # type: ignore[valid-type]


def _health(db: Session, owner_id: uuid.UUID) -> HealthOut:
    return HealthOut.build(service.health(db, owner_id), get_settings().linkedin_api_version)


@router.get("/integrations/linkedin", response_model=HealthOut)
def linkedin_health(user: User = Depends(current_user), db: Session = Depends(get_session)) -> HealthOut:
    return _health(db, user.id)


@router.post("/integrations/linkedin/connect", response_model=ConnectOut)
def connect(user: User = Depends(current_user), redis: Redis = Depends(get_redis)) -> ConnectOut:
    return ConnectOut(authorize_url=service.start(redis, user.id))


def _back(**query: str) -> RedirectResponse:
    return RedirectResponse(
        f"{get_settings().app_base_url}/integrations?{urlencode(query)}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/integrations/linkedin/callback", include_in_schema=False)
def callback(
    request: Request,
    state: str = Query("", max_length=200),
    code: str = Query("", max_length=2000),
    error: str = Query("", max_length=200),
    db: Session = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> RedirectResponse:
    """LinkedIn sends the browser back here. The state must be ours, unused, and belong to who is signed in."""
    owner_id = service.owner_for_state(redis, state)
    if owner_id is None:
        return _back(linkedin="error", reason="expired")
    try:
        user = auth.user_for_token(db, request.cookies.get(get_settings().session_cookie_name))
    except AppError:
        return _back(linkedin="error", reason="signed_out")
    if user.id != owner_id:
        return _back(linkedin="error", reason="wrong_user")
    if error or not code:
        return _back(
            linkedin="error", reason="declined" if error == "user_cancelled_authorize" else "refused"
        )
    try:
        service.complete(db, owner_id, code)
    except LinkedInError as exc:
        log.warning("linkedin.connect_failed", kind=exc.kind, status=exc.status)
        return _back(linkedin="error", reason=exc.kind)
    db.commit()
    return _back(linkedin="connected")


@router.post("/integrations/linkedin/check", response_model=HealthOut)
def check(user: User = Depends(current_user), db: Session = Depends(get_session)) -> HealthOut:
    account = service.get_account(db, user.id)
    if account is not None:
        service.check(db, account)
    return _health(db, user.id)


@router.delete("/integrations/linkedin", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(user: User = Depends(current_user), db: Session = Depends(get_session)) -> Response:
    service.disconnect(db, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/content/posts/{post_id}/publications", response_model=list[PublicationOut])
def post_publications(
    post_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[PublicationOut]:
    return [PublicationOut.build(p) for p in publishing.for_post(db, user.id, post_id)]


@router.post(
    "/content/posts/{post_id}/publications",
    response_model=PublicationOut,
    status_code=status.HTTP_201_CREATED,
)
def schedule(
    post_id: uuid.UUID,
    body: ScheduleIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PublicationOut:
    return PublicationOut.build(publishing.schedule(db, user.id, post_id, body.scheduled_for))


@router.get("/publications", response_model=PublicationPage)
def list_publications(
    status_: list[Status] = Query([], alias="status"),
    params: PageParams = Depends(page_params(25)),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PublicationPage:
    stmt = select(LinkedInPublication).where(LinkedInPublication.owner_id == user.id)
    if status_:
        stmt = stmt.where(LinkedInPublication.status.in_(status_))
    rows, total = paginate(
        db, stmt, params, [LinkedInPublication.scheduled_for.desc(), LinkedInPublication.id.desc()]
    )
    titles = dict(
        db.execute(
            select(ContentPost.id, ContentPost.title).where(ContentPost.id.in_([p.post_id for p in rows]))
        ).all()
    )
    return PublicationPage(
        items=[PublicationOut.build(p, titles.get(p.post_id)) for p in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.post("/publications/{publication_id}/cancel", response_model=PublicationOut)
def cancel(
    publication_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> PublicationOut:
    return PublicationOut.build(publishing.cancel(db, user.id, publication_id))


@router.post("/publications/{publication_id}/retry", response_model=PublicationOut)
def retry(
    publication_id: uuid.UUID,
    body: ScheduleIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PublicationOut:
    return PublicationOut.build(publishing.retry(db, user.id, publication_id, body.scheduled_for))


@router.post("/publications/{publication_id}/check", response_model=PublicationOut)
def resolve_check(
    publication_id: uuid.UUID,
    body: CheckIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> PublicationOut:
    return PublicationOut.build(
        publishing.resolve_check(db, user.id, publication_id, on_linkedin=body.on_linkedin, url=body.url)
    )


@router.get("/publications/{publication_id}/events", response_model=list[PublicationEventOut])
def publication_events(
    publication_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[PublicationEventOut]:
    return [PublicationEventOut.build(e) for e in publishing.history(db, user.id, publication_id)]

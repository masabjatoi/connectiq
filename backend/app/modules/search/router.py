"""Global search (Phase 11)."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.search import service

router = APIRouter(prefix="/api/v1", tags=["search"])


class HitOut(BaseModel):
    type: str
    id: str
    title: str
    subtitle: str | None
    snippet: str | None
    date: date | None
    status: str | None
    status_label: str | None
    contact_id: str | None


class GroupOut(BaseModel):
    type: str
    label: str
    total: int
    hits: list[HitOut]


class SearchOut(BaseModel):
    q: str
    # Set when the words were read as a country: "People whose country is Pakistan".
    interpreted_as: str | None = None
    groups: list[GroupOut]


@router.get("/search", response_model=SearchOut)
def search(
    q: str = Query(..., max_length=200),
    today: date = Query(..., description="Your local date."),
    types: str | None = Query(None, max_length=200, description="Comma-separated; all when empty."),
    since: date | None = None,
    until: date | None = None,
    status: str | None = None,
    limit: int = Query(5, ge=1, le=50),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> SearchOut:
    chosen = tuple(t for t in (types or "").split(",") if t) or service.TYPE_KEYS
    if any(t not in service.TYPE_KEYS for t in chosen):
        raise UnprocessableError("search.type", "Unknown result type.")
    groups = service.search(
        db, user.id, q, today, types=chosen, since=since, until=until, status=status, limit=limit
    )
    place = service.place_intent(q)
    return SearchOut(
        q=q,
        interpreted_as=(
            None
            if place is None
            else f"People whose country is {place.country}"
            + (f' and whose title or company has "{" ".join(place.role)}"' if place.role else "")
            if place.people_only
            else f"People whose country is {place.country}, and companies based there"
        ),
        groups=[
            GroupOut(
                type=g.type,
                label=g.label,
                total=g.total,
                hits=[
                    HitOut(
                        type=h.type,
                        id=str(h.id),
                        title=h.title,
                        subtitle=h.subtitle,
                        snippet=h.snippet,
                        date=h.date,
                        status=h.status,
                        status_label=h.status_label,
                        contact_id=str(h.contact_id) if h.contact_id else None,
                    )
                    for h in g.hits
                ],
            )
            for g in groups
        ],
    )

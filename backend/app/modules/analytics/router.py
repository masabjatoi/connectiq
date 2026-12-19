from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.modules.analytics import service
from app.modules.auth.deps import current_user
from app.modules.auth.models import User

router = APIRouter(prefix="/api/v1", tags=["analytics"])


@router.get("/analytics")
def analytics(
    today: date = Query(..., description="Your local date."),
    since: date | None = None,
    until: date | None = None,
    country: str | None = Query(None, max_length=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> dict[str, Any]:
    until = until or today
    since = since or until - timedelta(days=89)
    return service.report(db, user.id, since, until, country or None)

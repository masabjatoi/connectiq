from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.dashboard.service import DashboardOut, dashboard

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(user: User = Depends(current_user), db: Session = Depends(get_session)) -> DashboardOut:
    return dashboard(db, user.id, date.today())

"""Who is calling. Every owned route depends on `current_user`."""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_session
from app.modules.auth import service
from app.modules.auth.models import User


def current_user(request: Request, db: Session = Depends(get_session)) -> User:
    token = request.cookies.get(get_settings().session_cookie_name)
    return service.user_for_token(db, token)

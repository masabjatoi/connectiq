"""Who is calling. Every owned route depends on `current_user`."""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import email
from app.core.errors import PermissionDeniedError
from app.db.session import get_session
from app.modules.auth import service
from app.modules.auth.models import User


def must_verify(user: User) -> bool:
    """Whether this account has to confirm its email first. Never without a way to send the link."""
    return get_settings().require_verified_email and email.configured() and user.email_verified_at is None


def signed_in_user(request: Request, db: Session = Depends(get_session)) -> User:
    """For the account's own routes, which work before the email is confirmed."""
    return service.user_for_token(db, request.cookies.get(get_settings().session_cookie_name))


def current_user(user: User = Depends(signed_in_user)) -> User:
    if must_verify(user):
        raise PermissionDeniedError("auth.email_unverified", "Confirm your email address first.")
    return user

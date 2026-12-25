"""Accounts and cookie sessions. No FastAPI imports: the router adapts HTTP to these functions."""

import contextlib
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AuthenticationError, ConflictError, PermissionDeniedError, RateLimitedError
from app.core.logging import get_logger
from app.modules.auth.models import User, UserSession

log = get_logger(__name__)
_hasher = PasswordHasher()
# Verified against when the email is unknown, so a miss takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash("not-a-real-password-for-timing")

INVALID_LOGIN = ("auth.invalid_credentials", "That email and password don't match an account.")


@dataclass(frozen=True)
class NewSession:
    user: User
    token: str
    expires_at: datetime


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()


def register(session: Session, email: str, password: str) -> NewSession:
    if not get_settings().allow_registration:
        raise PermissionDeniedError("auth.registration_closed", "New accounts can't be created here.")
    email = normalize_email(email)
    if session.scalars(select(User).where(User.email == email)).first() is not None:
        raise ConflictError("auth.email_taken", "An account with that email already exists.")
    user = User(email=email, password_hash=_hasher.hash(password))
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        raise ConflictError("auth.email_taken", "An account with that email already exists.") from None
    return open_session(session, user)


def limit(redis: Redis, what: str, most: int, window_seconds: int) -> None:
    """Count one use of `what` and refuse it past `most` in the window. The key holds a hash, never an address."""
    key = "limit:" + hashlib.sha256(what.encode()).hexdigest()
    try:
        pipe = redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds, nx=True)  # counted from the first use
        used = int(pipe.execute()[0])
        wait = int(redis.ttl(key)) if used > most else 0
    except RedisError:
        log.warning("auth.rate_limit_unavailable")
        return
    if used > most:
        raise RateLimitedError(
            "auth.too_many_requests",
            "You've asked for this too many times. Wait a while and try again.",
            retry_after=wait if wait > 0 else window_seconds,
        )


def _check_rate(redis: Redis, email: str, client_ip: str) -> str:
    s = get_settings()
    key = "login:" + hashlib.sha256(f"{email}|{client_ip}".encode()).hexdigest()
    try:
        attempts = int(redis.get(key) or 0)
        if attempts >= s.login_max_attempts:
            ttl = int(redis.ttl(key) or s.login_window_seconds)
            raise RateLimitedError(
                "auth.too_many_attempts",
                "Too many sign-in attempts. Wait a few minutes and try again.",
                retry_after=ttl if ttl > 0 else s.login_window_seconds,
            )
    except RedisError:
        log.warning("auth.rate_limit_unavailable")  # fail open: a Redis outage must not lock everyone out
    return key


def _record_failure(redis: Redis, key: str) -> None:
    try:
        pipe = redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, get_settings().login_window_seconds)
        pipe.execute()
    except RedisError:
        log.warning("auth.rate_limit_unavailable")


def login(session: Session, redis: Redis, email: str, password: str, client_ip: str) -> NewSession:
    email = normalize_email(email)
    key = _check_rate(redis, email, client_ip)
    user = session.scalars(
        select(User).where(User.email == email, User.deletion_requested_at.is_(None))
    ).first()
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
        if user is None:
            raise VerifyMismatchError
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        _record_failure(redis, key)
        raise AuthenticationError(*INVALID_LOGIN) from None
    with contextlib.suppress(RedisError):
        redis.delete(key)
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = _hasher.hash(password)
    return open_session(session, user)


def check_password(redis: Redis, user: User, password: str, client_ip: str) -> None:
    """Ask for the password again before something that can't be undone. Wrong answers count as failed sign-ins."""
    key = _check_rate(redis, user.email, client_ip)
    try:
        _hasher.verify(user.password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        _record_failure(redis, key)
        raise PermissionDeniedError("auth.wrong_password", "That password isn't right.") from None


def set_password(user: User, password: str) -> None:
    user.password_hash = _hasher.hash(password)


def open_session(session: Session, user: User) -> NewSession:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(hours=get_settings().session_ttl_hours)
    session.add(UserSession(user_id=user.id, token_hash=_hash_token(token), expires_at=expires))
    session.flush()
    return NewSession(user, token, expires)


def user_for_token(session: Session, token: str | None) -> User:
    if not token or len(token) > 200:
        raise AuthenticationError("auth.unauthenticated", "Please sign in.")
    found = session.scalars(select(UserSession).where(UserSession.token_hash == _hash_token(token))).first()
    if found is None or found.revoked_at is not None or found.expires_at <= datetime.now(UTC):
        raise AuthenticationError("auth.unauthenticated", "Please sign in.")
    user = session.get(User, found.user_id)
    if user is None or user.deletion_requested_at is not None:
        raise AuthenticationError("auth.unauthenticated", "Please sign in.")
    return user


def logout(session: Session, token: str | None) -> None:
    if not token:
        return
    found = session.scalars(select(UserSession).where(UserSession.token_hash == _hash_token(token))).first()
    if found is not None and found.revoked_at is None:
        found.revoked_at = datetime.now(UTC)


def user_id_of(user: User) -> uuid.UUID:
    return user.id

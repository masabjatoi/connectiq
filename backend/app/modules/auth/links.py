"""One-time links sent by email: confirm an address, choose a new password.

The worker makes the token and sends it, so a token never passes through the queue; the database keeps only its
hash. The link carries the token after a `#`, which browsers don't send to servers, so it stays out of access logs.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from redis import Redis
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import email
from app.core.errors import UnprocessableError
from app.core.logging import get_logger
from app.core.tasks import enqueue_after_commit
from app.db.session import unit_of_work
from app.modules.auth import service
from app.modules.auth.models import AccountToken, User, UserSession
from app.modules.extension import service as extension

log = get_logger(__name__)
Purpose = Literal["verify_email", "reset_password"]
SEND_TASK = "auth.send_link"
LIFETIME: dict[str, timedelta] = {"verify_email": timedelta(days=3), "reset_password": timedelta(hours=1)}
PATHS = {"verify_email": "/verify-email", "reset_password": "/reset-password"}
SENDS_PER_HOUR = 5
SENDS_PER_HOUR_PER_ADDRESS = 30  # one network address, across all accounts


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- Asking for a link -------------------------------------------------------------------------------------------


def _require_email() -> None:
    if not email.configured():
        raise UnprocessableError(
            "auth.email_not_set_up",
            "This ConnectIQ can't send email yet. Ask the person who runs it for a link.",
        )


def request_verification(db: Session, redis: Redis, user: User) -> None:
    _require_email()
    if user.email_verified_at is not None:
        return
    service.limit(redis, f"verify:{user.id}", SENDS_PER_HOUR, 3600)
    enqueue_after_commit(db, SEND_TASK, (str(user.id), "verify_email"))


def request_reset(db: Session, redis: Redis, address: str, client_ip: str) -> None:
    """The answer, and the work done here, are the same whether or not the account exists."""
    _require_email()
    address = service.normalize_email(address)
    service.limit(redis, f"reset:{address}", SENDS_PER_HOUR, 3600)
    service.limit(redis, f"reset-ip:{client_ip}", SENDS_PER_HOUR_PER_ADDRESS, 3600)
    user_id = db.scalar(select(User.id).where(User.email == address, User.deletion_requested_at.is_(None)))
    enqueue_after_commit(db, SEND_TASK, (str(user_id or uuid.uuid4()), "reset_password"))


# --- Making and sending one --------------------------------------------------------------------------------------


def create(db: Session, user: User, purpose: Purpose) -> str:
    """A new link. Earlier unused links for the same purpose stop working."""
    db.execute(
        delete(AccountToken).where(
            AccountToken.user_id == user.id, AccountToken.purpose == purpose, AccountToken.used_at.is_(None)
        )
    )
    token = secrets.token_urlsafe(32)
    db.add(
        AccountToken(
            user_id=user.id, purpose=purpose, token_hash=_hash(token), expires_at=_now() + LIFETIME[purpose]
        )
    )
    db.flush()
    return f"{get_settings().app_base_url.rstrip('/')}{PATHS[purpose]}#token={token}"


def _letter(purpose: str, link: str) -> tuple[str, str]:
    if purpose == "verify_email":
        return "Confirm your email for ConnectIQ", (
            "Hello,\n\nConfirm that this is your email address by opening this link:\n\n"
            f"{link}\n\nIt works once, for 3 days. "
            "If you didn't create a ConnectIQ account, ignore this email.\n"
        )
    return "Choose a new ConnectIQ password", (
        "Hello,\n\nSomeone asked to reset the password of your ConnectIQ account. To choose a new one, open this "
        f"link:\n\n{link}\n\nIt works once, for 1 hour. "
        "If it wasn't you, ignore this email: your password stays the same.\n"
    )


def send(user_id: uuid.UUID, purpose: Purpose) -> bool:
    """Worker: make a link and email it. False when there is nobody to send it to."""
    with unit_of_work() as db:
        user = db.get(User, user_id)
        if user is None or user.deletion_requested_at is not None:
            return False
        if purpose == "verify_email" and user.email_verified_at is not None:
            return False
        address = user.email
        link = create(db, user, purpose)
    subject, text = _letter(purpose, link)
    email.send(address, subject, text)
    log.info("auth.link_sent", purpose=purpose)
    return True


# --- Using one ---------------------------------------------------------------------------------------------------


def _use(db: Session, token: str, purpose: Purpose) -> User:
    found = db.scalars(
        select(AccountToken)
        .where(AccountToken.token_hash == _hash(token), AccountToken.purpose == purpose)
        .with_for_update()
    ).first()
    user = db.get(User, found.user_id) if found is not None else None
    if (
        found is None
        or user is None
        or found.used_at is not None
        or found.expires_at <= _now()
        or user.deletion_requested_at is not None
    ):
        raise UnprocessableError(
            "auth.link_invalid", "This link has expired or was already used. Ask for a new one."
        )
    found.used_at = _now()
    return user


def verify_email(db: Session, token: str) -> None:
    user = _use(db, token, "verify_email")
    user.email_verified_at = user.email_verified_at or _now()


def reset_password(db: Session, token: str, password: str) -> service.NewSession:
    """Set the new password, sign out everywhere else, and sign in here."""
    user = _use(db, token, "reset_password")
    service.set_password(user, password)
    user.email_verified_at = user.email_verified_at or _now()  # the link reached this address
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    extension.revoke_all(db, user.id)
    return service.open_session(db, user)


def prune(db: Session) -> None:
    """Forget links that stopped working a week ago."""
    db.execute(delete(AccountToken).where(AccountToken.expires_at < _now() - timedelta(days=7)))

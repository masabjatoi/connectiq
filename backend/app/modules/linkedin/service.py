"""Connecting, checking and disconnecting your LinkedIn account."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from redis import Redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.errors import AppError, NotFoundError, UnprocessableError
from app.core.logging import get_logger
from app.modules.events.service import emit
from app.modules.linkedin import capabilities, client
from app.modules.linkedin.client import LinkedInError
from app.modules.linkedin.models import LinkedInAccount, LinkedInPublication

log = get_logger(__name__)
STATE_TTL_SECONDS = 600


class NotConfiguredError(AppError):
    status_code = 503


def _now() -> datetime:
    return datetime.now(UTC)


def _state_key(state: str) -> str:
    return "linkedin:oauth:" + hashlib.sha256(state.encode()).hexdigest()


def get_account(db: Session, owner_id: uuid.UUID) -> LinkedInAccount | None:
    return db.scalars(select(LinkedInAccount).where(LinkedInAccount.owner_id == owner_id)).first()


def start(redis: Redis, owner_id: uuid.UUID) -> str:
    """The LinkedIn consent URL. The state is single-use, tied to you, and expires in ten minutes."""
    if not client.configured():
        raise NotConfiguredError("linkedin.not_configured", "LinkedIn isn't set up in ConnectIQ yet.")
    if not crypto.configured():
        raise NotConfiguredError(
            "linkedin.no_encryption_key",
            "Set TOKEN_ENCRYPTION_KEY in .env so LinkedIn tokens can be stored safely.",
        )
    state = secrets.token_urlsafe(32)
    redis.set(_state_key(state), str(owner_id), ex=STATE_TTL_SECONDS)
    return client.authorize_url(state)


def owner_for_state(redis: Redis, state: str) -> uuid.UUID | None:
    raw = redis.getdel(_state_key(state)) if state else None
    if raw is None:
        return None
    return uuid.UUID(raw.decode() if isinstance(raw, bytes) else str(raw))


def complete(db: Session, owner_id: uuid.UUID, code: str) -> LinkedInAccount:
    """Exchange the code, find out who signed in, and store the tokens encrypted."""
    tokens = client.exchange_code(code)
    member = client.userinfo(tokens.access_token)
    account = get_account(db, owner_id)
    if account is not None and account.member_id != member.member_id:
        # A different LinkedIn member: what was scheduled for the old one must not go out as the new one.
        _cancel_scheduled(db, owner_id, "Cancelled: a different LinkedIn account was connected.")
    if account is None:
        account = LinkedInAccount(owner_id=owner_id, member_id=member.member_id, access_token_enc="")
        db.add(account)
    account.member_id = member.member_id
    account.name, account.email, account.picture_url = member.name, member.email, member.picture_url
    account.scopes = tokens.scopes
    account.access_token_enc = crypto.encrypt(tokens.access_token)
    account.refresh_token_enc = crypto.encrypt(tokens.refresh_token) if tokens.refresh_token else None
    account.expires_at, account.refresh_expires_at = tokens.expires_at, tokens.refresh_expires_at
    account.status, account.last_error = "connected", None
    account.connected_at = account.last_checked_at = _now()
    db.flush()
    emit(db, owner_id, "linkedin.connected", {"name": member.name, "scopes": tokens.scopes})
    log.info("linkedin.connected", scopes=tokens.scopes)
    return account


def _cancel_scheduled(db: Session, owner_id: uuid.UUID, note: str) -> int:
    from app.modules.linkedin import publishing  # publishing imports this module

    rows = db.scalars(
        select(LinkedInPublication).where(
            LinkedInPublication.owner_id == owner_id, LinkedInPublication.status == "scheduled"
        )
    ).all()
    for p in rows:
        publishing.move(db, p, "cancelled", note)
    return len(rows)


def mark_expired(db: Session, account: LinkedInAccount, reason: str) -> None:
    if account.status != "expired":
        account.status = "expired"
        emit(db, account.owner_id, "linkedin.expired", {"reason": reason})
    account.last_error = reason


def access_token(db: Session, account: LinkedInAccount) -> str:
    """A usable access token, refreshed first when LinkedIn gave this app a refresh token."""
    if account.status != "connected":
        raise LinkedInError("auth", "The LinkedIn connection needs to be renewed.")
    if account.expires_at is not None and account.expires_at <= _now():
        refresh_token = crypto.decrypt(account.refresh_token_enc) if account.refresh_token_enc else None
        refresh_ok = account.refresh_expires_at is None or account.refresh_expires_at > _now()
        if not refresh_token or not refresh_ok:
            mark_expired(db, account, "The LinkedIn access token expired after 60 days.")
            raise LinkedInError("auth", "The LinkedIn connection expired. Reconnect LinkedIn.")
        try:
            tokens = client.refresh(refresh_token)
        except LinkedInError as exc:
            if exc.kind == "auth":
                mark_expired(db, account, "LinkedIn refused to renew the connection.")
            raise
        account.access_token_enc = crypto.encrypt(tokens.access_token)
        if tokens.refresh_token:
            account.refresh_token_enc = crypto.encrypt(tokens.refresh_token)
        account.expires_at = tokens.expires_at
        if tokens.scopes:
            account.scopes = tokens.scopes
    token = crypto.decrypt(account.access_token_enc)
    if token is None:
        mark_expired(db, account, "The stored token can't be read (the encryption key changed).")
        raise LinkedInError("auth", "Reconnect LinkedIn: the stored token can't be read.")
    return token


def check(db: Session, account: LinkedInAccount) -> LinkedInAccount:
    """Ask LinkedIn whether the token still works. Read-only: it never posts anything."""
    try:
        member = client.userinfo(access_token(db, account))
    except LinkedInError as exc:
        account.last_checked_at = _now()
        if exc.kind in ("auth", "permission"):
            mark_expired(db, account, exc.message)
        else:
            account.last_error = exc.message
        emit(db, account.owner_id, "linkedin.checked", {"ok": False})
        db.flush()
        return account
    account.name, account.picture_url = member.name or account.name, member.picture_url or account.picture_url
    account.last_checked_at, account.last_error = _now(), None
    emit(db, account.owner_id, "linkedin.checked", {"ok": True})
    db.flush()
    return account


def disconnect(db: Session, owner_id: uuid.UUID) -> None:
    """Forget the tokens. LinkedIn has no revoke endpoint for these apps: remove the app on LinkedIn too."""
    account = get_account(db, owner_id)
    if account is None:
        raise NotFoundError("linkedin.not_connected", "No LinkedIn account is connected.")
    cancelled = _cancel_scheduled(db, owner_id, "Cancelled: LinkedIn was disconnected.")
    db.delete(account)
    emit(db, owner_id, "linkedin.disconnected", {"cancelled_publications": cancelled})
    db.flush()


def require_publishing(db: Session, owner_id: uuid.UUID) -> LinkedInAccount:
    account = get_account(db, owner_id)
    caps = capabilities.evaluate(
        account.scopes if account else None,
        configured=client.configured(),
        status=account.status if account else None,
        expires_at=account.expires_at if account else None,
    )
    if account is None or not capabilities.can(caps, "publish_member"):
        cap = next(c for c in caps if c.key == "publish_member")
        raise UnprocessableError(
            "linkedin.cannot_publish",
            f"{cap.reason} {cap.action or ''}".strip(),
            details={"capability": cap.key},
        )
    return account


@dataclass(frozen=True)
class Health:
    configured: bool
    encryption_ready: bool
    account: LinkedInAccount | None
    caps: list[capabilities.Capability]
    counts: dict[str, int]
    last_published_at: datetime | None
    actions: list[str]


def health(db: Session, owner_id: uuid.UUID) -> Health:
    account = get_account(db, owner_id)
    configured = client.configured()
    caps = capabilities.evaluate(
        account.scopes if account else None,
        configured=configured,
        status=account.status if account else None,
        expires_at=account.expires_at if account else None,
    )
    counts = dict(
        db.execute(
            select(LinkedInPublication.status, func.count())
            .where(LinkedInPublication.owner_id == owner_id)
            .group_by(LinkedInPublication.status)
        ).all()
    )
    last = db.scalar(
        select(func.max(LinkedInPublication.published_at)).where(LinkedInPublication.owner_id == owner_id)
    )
    actions: list[str] = []
    if not configured:
        actions.append(
            "Create a LinkedIn developer app and add LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET to .env."
        )
    if not crypto.configured():
        actions.append("Add TOKEN_ENCRYPTION_KEY to .env so tokens can be stored encrypted.")
    if configured and account is None:
        actions.append("Connect your LinkedIn account.")
    if account is not None and account.status != "connected":
        actions.append("Reconnect LinkedIn: the connection has expired.")
    elif account is not None and account.expires_at and (account.expires_at - _now()).days < 7:
        actions.append(
            f"Reconnect LinkedIn before {account.expires_at:%d %b %Y}: the connection expires then."
        )
    if counts.get("needs_check"):
        actions.append(
            f"Check {counts['needs_check']} post(s) on LinkedIn: ConnectIQ couldn't confirm they went out."
        )
    if counts.get("failed"):
        actions.append(f"{counts['failed']} post(s) failed to publish. Open Content to retry them.")
    if account is not None and not capabilities.can(caps, "publish_member") and account.status == "connected":
        actions.append("Add the Share on LinkedIn product to your LinkedIn app, then reconnect to publish.")
    return Health(configured, crypto.configured(), account, caps, counts, last, actions)

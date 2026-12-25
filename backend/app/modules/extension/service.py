"""Pairing browser extensions, checking their tokens, and the small set of things an extension can do."""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    RateLimitedError,
    UnprocessableError,
)
from app.core.logging import get_logger
from app.modules.activity import service as activity
from app.modules.connections.normalize import normalize_profile_url
from app.modules.contacts.models import Contact
from app.modules.content.models import ContentPost
from app.modules.events.service import emit
from app.modules.extension.models import ExtensionInstallation
from app.modules.linkedin.models import LinkedInPublication
from app.modules.outreach.models import Outreach

log = get_logger(__name__)
PAIRING_MINUTES = 10
MAX_CODE_ATTEMPTS = 5
PAIRINGS_PER_HOUR = 20
CODE_ALPHABET = "BCDFGHJKLMNPQRSTVWXZ23456789"  # no vowels, 0/O or 1/I: easy to read and never a word
SEEN_EVERY = timedelta(minutes=1)


@dataclass(frozen=True)
class NewPairing:
    installation: ExtensionInstallation
    secret: str
    user_code: str


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _clean_code(code: str) -> str:
    return code.replace("-", "").replace(" ", "").upper()


def _limit(redis: Redis, client_ip: str) -> None:
    key = "extension:pairings:" + _hash(client_ip)
    try:
        used = int(redis.incr(key))
        if used == 1:
            redis.expire(key, 3600)
    except RedisError:
        log.warning("extension.rate_limit_unavailable")
        return
    if used > PAIRINGS_PER_HOUR:
        raise RateLimitedError(
            "extension.too_many", "Too many pairing attempts. Try again later.", retry_after=3600
        )


def start_pairing(db: Session, redis: Redis, name: str, version: str | None, client_ip: str) -> NewPairing:
    _limit(redis, client_ip)
    now = _now()
    # Abandoned requests were never tied to anyone; clear them so they don't pile up.
    db.execute(
        delete(ExtensionInstallation).where(
            ExtensionInstallation.owner_id.is_(None),
            ExtensionInstallation.pairing_expires_at < now - timedelta(days=1),
        )
    )
    secret = secrets.token_urlsafe(32)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    row = ExtensionInstallation(
        name=name,
        version=version,
        status="pending",
        user_code_hash=_hash(code),
        secret_hash=_hash(secret),
        pairing_expires_at=now + timedelta(minutes=PAIRING_MINUTES),
    )
    db.add(row)
    db.flush()
    return NewPairing(row, secret, f"{code[:4]}-{code[4:]}")


def pending(db: Session, pairing_id: uuid.UUID, *, lock: bool = False) -> ExtensionInstallation:
    row = db.get(ExtensionInstallation, pairing_id, with_for_update=lock)
    if row is None or row.status != "pending" or row.pairing_expires_at <= _now():
        raise NotFoundError(
            "extension.pairing_gone", "This pairing request has expired. Start again in the extension."
        )
    return row


def approve(db: Session, owner_id: uuid.UUID, pairing_id: uuid.UUID, code: str) -> ExtensionInstallation:
    """You type the code the extension shows, so a link someone else sent you can't pair their browser."""
    row = pending(db, pairing_id, lock=True)
    if not hmac.compare_digest(row.user_code_hash, _hash(_clean_code(code))):
        row.code_attempts += 1
        left = MAX_CODE_ATTEMPTS - row.code_attempts
        if left <= 0:
            row.status, row.revoked_at = "revoked", _now()
        db.commit()  # the count must survive the error response, or guessing would be unlimited
        raise UnprocessableError(
            "extension.wrong_code",
            "That code doesn't match the one in the extension."
            if left > 0
            else "Too many wrong codes. Start again in the extension.",
            details={"attempts_left": max(left, 0)},
        )
    row.owner_id, row.status, row.approved_at = owner_id, "approved", _now()
    db.flush()
    return row


def collect_token(db: Session, pairing_id: uuid.UUID, secret: str) -> tuple[str, str | None, datetime | None]:
    """(status, token, expires_at). The token is returned once, to whoever holds the pairing secret."""
    row = db.get(ExtensionInstallation, pairing_id, with_for_update=True)
    if row is None or not hmac.compare_digest(row.secret_hash, _hash(secret)):
        raise NotFoundError(
            "extension.pairing_gone", "This pairing request has expired. Start again in the extension."
        )
    if row.status == "revoked" or (
        row.status in ("pending", "approved") and row.pairing_expires_at <= _now()
    ):
        raise NotFoundError(
            "extension.pairing_gone", "This pairing request has expired. Start again in the extension."
        )
    if row.status == "pending":
        return "pending", None, None
    if row.status == "active" or row.owner_id is None:
        raise ConflictError("extension.already_paired", "This pairing was already used.")
    token = "ciq_ext_" + secrets.token_urlsafe(32)
    now = _now()
    row.token_hash, row.status, row.last_seen_at = _hash(token), "active", now
    row.expires_at = now + timedelta(days=get_settings().extension_token_days)
    emit(db, row.owner_id, "extension.paired", {"installation_id": str(row.id), "name": row.name})
    db.flush()
    return "active", token, row.expires_at


def for_token(db: Session, token: str | None) -> ExtensionInstallation:
    row = (
        db.scalars(
            select(ExtensionInstallation).where(ExtensionInstallation.token_hash == _hash(token))
        ).first()
        if token
        else None
    )
    now = _now()
    if row is None or row.status != "active" or row.owner_id is None:
        raise AuthenticationError("extension.not_paired", "This extension isn't paired. Pair it again.")
    if row.expires_at is not None and row.expires_at <= now:
        raise AuthenticationError("extension.expired", "This pairing has expired. Pair the extension again.")
    if row.last_seen_at is None or now - row.last_seen_at > SEEN_EVERY:
        row.last_seen_at = now
    return row


def installations(db: Session, owner_id: uuid.UUID) -> list[ExtensionInstallation]:
    return list(
        db.scalars(
            select(ExtensionInstallation)
            .where(ExtensionInstallation.owner_id == owner_id, ExtensionInstallation.status == "active")
            .order_by(ExtensionInstallation.approved_at.desc())
        )
    )


def revoke(db: Session, owner_id: uuid.UUID, installation_id: uuid.UUID) -> None:
    row = db.get(ExtensionInstallation, installation_id)
    if row is None or row.owner_id != owner_id:
        raise NotFoundError("extension.not_found", "We couldn't find that extension.")
    if row.status != "revoked":
        row.status, row.revoked_at, row.token_hash = "revoked", _now(), None
        emit(db, owner_id, "extension.revoked", {"installation_id": str(row.id), "name": row.name})
        db.flush()


def revoke_all(db: Session, owner_id: uuid.UUID) -> None:
    for row in installations(db, owner_id):
        revoke(db, owner_id, row.id)


# --- What a paired extension can see and do ------------------------------------------------------------------------


def summary(db: Session, owner_id: uuid.UUID, today: date) -> dict[str, Any]:
    sections = activity.work(db, owner_id, today)
    next_up = db.execute(
        select(LinkedInPublication.scheduled_for, ContentPost.title)
        .join(ContentPost, ContentPost.id == LinkedInPublication.post_id)
        .where(LinkedInPublication.owner_id == owner_id, LinkedInPublication.status == "scheduled")
        .order_by(LinkedInPublication.scheduled_for)
        .limit(1)
    ).first()
    attention = db.scalar(
        select(func.count())
        .select_from(LinkedInPublication)
        .where(
            LinkedInPublication.owner_id == owner_id,
            LinkedInPublication.status.in_(("failed", "needs_check")),
        )
    )
    return {
        "overdue": sections["overdue"].total,
        "due_today": sections["today"].total,
        "publishing_attention": attention or 0,
        "next_post": {"title": next_up.title, "scheduled_for": next_up.scheduled_for} if next_up else None,
    }


def lookup(db: Session, owner_id: uuid.UUID, profile_url: str) -> tuple[Contact | None, Outreach | None]:
    """Your own record of the person at this address. Nothing is fetched from LinkedIn."""
    profile = normalize_profile_url(profile_url)
    if profile is None:
        raise UnprocessableError("extension.not_a_profile", "That isn't a LinkedIn profile address.")
    contact = db.scalars(
        select(Contact).where(Contact.owner_id == owner_id, Contact.profile_key == profile.key)
    ).first()
    if contact is None:
        return None, None
    latest = db.scalars(
        select(Outreach)
        .where(Outreach.owner_id == owner_id, Outreach.contact_id == contact.id)
        .order_by(Outreach.updated_at.desc())
    ).first()
    return contact, latest

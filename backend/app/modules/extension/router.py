"""Pairing (from the web app and the extension) and the extension's own small, token-authenticated API."""

import uuid
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from redis import Redis
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AuthenticationError
from app.core.redis import get_redis
from app.db.session import get_session
from app.modules.activity import service as activity
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.career import service as career
from app.modules.enrichment import saved_posts
from app.modules.events import service as events
from app.modules.extension import service
from app.modules.extension.models import ExtensionInstallation
from app.modules.linkedin import service as linkedin

router = APIRouter(prefix="/api/v1/extension", tags=["extension"])


def current_extension(request: Request, db: Session = Depends(get_session)) -> ExtensionInstallation:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AuthenticationError("extension.not_paired", "This extension isn't paired. Pair it again.")
    return service.for_token(db, token.strip())


def _owner(ext: ExtensionInstallation = Depends(current_extension)) -> uuid.UUID:
    assert ext.owner_id is not None  # for_token refuses installations without an owner
    return ext.owner_id


class PairingIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    version: str | None = Field(None, max_length=20)


class PairingOut(BaseModel):
    pairing_id: uuid.UUID
    secret: str
    user_code: str
    approve_url: str
    expires_at: datetime
    poll_seconds: int = 3


class PairingInfo(BaseModel):
    name: str
    version: str | None
    created_at: datetime
    expires_at: datetime


class ApproveIn(BaseModel):
    code: str = Field(min_length=8, max_length=20)


class CollectIn(BaseModel):
    secret: str = Field(min_length=20, max_length=200)


class CollectOut(BaseModel):
    status: str
    token: str | None = None
    expires_at: datetime | None = None


class InstallationOut(BaseModel):
    id: uuid.UUID
    name: str
    version: str | None
    approved_at: datetime | None
    last_seen_at: datetime | None
    expires_at: datetime | None


class NoteIn(BaseModel):
    contact_id: uuid.UUID
    text: str = Field(min_length=1, max_length=2000)


class SaveIn(BaseModel):
    url: str = Field(max_length=2000)
    notes: str | None = Field(None, max_length=2000)

    @field_validator("url")
    @classmethod
    def _linkedin_post(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith(("https://www.linkedin.com/feed/update/", "https://www.linkedin.com/posts/")):
            raise ValueError("Only the address of a LinkedIn post can be saved here.")
        return v


# --- Pairing -------------------------------------------------------------------------------------------------------


@router.post("/pairings", response_model=PairingOut, status_code=status.HTTP_201_CREATED)
def start_pairing(
    body: PairingIn, request: Request, db: Session = Depends(get_session), redis: Redis = Depends(get_redis)
) -> PairingOut:
    ip = request.client.host if request.client else "unknown"
    new = service.start_pairing(db, redis, body.name, body.version, ip)
    # The code isn't in the link on purpose: you read it off the extension and type it.
    link = f"{get_settings().app_base_url}/integrations?{urlencode({'pair': str(new.installation.id)})}"
    return PairingOut(
        pairing_id=new.installation.id,
        secret=new.secret,
        user_code=new.user_code,
        approve_url=link,
        expires_at=new.installation.pairing_expires_at,
    )


@router.get("/pairings/{pairing_id}", response_model=PairingInfo)
def pairing_info(
    pairing_id: uuid.UUID, _: User = Depends(current_user), db: Session = Depends(get_session)
) -> PairingInfo:
    row = service.pending(db, pairing_id)
    return PairingInfo(
        name=row.name, version=row.version, created_at=row.created_at, expires_at=row.pairing_expires_at
    )


@router.post("/pairings/{pairing_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve(
    pairing_id: uuid.UUID,
    body: ApproveIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    service.approve(db, user.id, pairing_id, body.code)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/pairings/{pairing_id}/token", response_model=CollectOut)
def collect(pairing_id: uuid.UUID, body: CollectIn, db: Session = Depends(get_session)) -> CollectOut:
    state, token, expires_at = service.collect_token(db, pairing_id, body.secret)
    return CollectOut(status=state, token=token, expires_at=expires_at)


@router.get("/installations", response_model=list[InstallationOut])
def installations(
    user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[InstallationOut]:
    return [
        InstallationOut(
            id=i.id,
            name=i.name,
            version=i.version,
            approved_at=i.approved_at,
            last_seen_at=i.last_seen_at,
            expires_at=i.expires_at,
        )
        for i in service.installations(db, user.id)
    ]


@router.delete("/installations/{installation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke(
    installation_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.revoke(db, user.id, installation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- The extension's API (Authorization: Bearer) --------------------------------------------------------------------


@router.get("/status")
def extension_status(
    today: date | None = None,
    ext: ExtensionInstallation = Depends(current_extension),
    db: Session = Depends(get_session),
) -> dict[str, Any]:
    assert ext.owner_id is not None
    h = linkedin.health(db, ext.owner_id)
    return {
        "expires_at": ext.expires_at,
        "linkedin": {
            "configured": h.configured,
            "status": h.account.status if h.account else None,
            "can_publish": any(c.key == "publish_member" and c.available for c in h.caps),
        },
        **service.summary(db, ext.owner_id, today or datetime.now(UTC).date()),
        "last_event_id": events.latest_id(db, ext.owner_id),
    }


@router.get("/lookup")
def lookup(
    profile_url: str = Query(max_length=2000),
    owner_id: uuid.UUID = Depends(_owner),
    db: Session = Depends(get_session),
) -> dict[str, Any]:
    c, o = service.lookup(db, owner_id, profile_url)
    if c is None:
        return {"found": False}
    return {
        "found": True,
        "contact": {
            "id": c.id,
            "name": c.full_name,
            "position": c.position,
            "company": c.company_name,
            "country": c.country,
            "country_state": (c.field_status or {}).get("country"),
            "city": c.city,
            "connected_on": c.connected_on,
            "last_message_at": c.last_message_at,
            "last_reply_at": c.last_reply_at,
        },
        "outreach": {"status": o.status, "next_follow_up_on": o.next_follow_up_on} if o else None,
    }


@router.post("/notes", status_code=status.HTTP_201_CREATED)
def add_note(
    body: NoteIn, owner_id: uuid.UUID = Depends(_owner), db: Session = Depends(get_session)
) -> dict[str, Any]:
    text = body.text.strip()
    first_line = text.splitlines()[0][:120] if text else ""
    a = activity.save_activity(
        db, owner_id, {"kind": "note", "title": first_line, "details": text, "contact_id": body.contact_id}
    )
    return {"id": a.id}


@router.post("/saved", status_code=status.HTTP_201_CREATED)
def save_post(
    body: SaveIn, owner_id: uuid.UUID = Depends(_owner), db: Session = Depends(get_session)
) -> dict[str, Any]:
    item = career.save_item(db, owner_id, {"kind": "post", "url": body.url, "notes": body.notes})
    saved_posts.start_for_new(db, owner_id, item)
    return {"id": item.id}


@router.get("/events")
def extension_events(
    after: int = Query(ge=0), owner_id: uuid.UUID = Depends(_owner), db: Session = Depends(get_session)
) -> dict[str, Any]:
    found = [events.as_dict(e) for e in events.after(db, owner_id, after)]
    return {"events": found, "last_id": found[-1]["id"] if found else after}


@router.post("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    ext: ExtensionInstallation = Depends(current_extension), db: Session = Depends(get_session)
) -> Response:
    assert ext.owner_id is not None
    service.revoke(db, ext.owner_id, ext.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

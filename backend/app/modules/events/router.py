"""Live updates: a Server-Sent Events stream for the web app, and a plain list for clients that poll."""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.db.session import get_session, new_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.events import service

router = APIRouter(prefix="/api/v1", tags=["events"])


def _read(owner_id: uuid.UUID, last_id: int) -> list[dict[str, object]]:
    db = new_session()
    try:
        return [service.as_dict(e) for e in service.after(db, owner_id, last_id)]
    finally:
        db.close()


def _start(owner_id: uuid.UUID) -> int:
    db = new_session()
    try:
        return service.latest_id(db, owner_id)
    finally:
        db.close()


@router.get("/events")
def list_events(
    after: int = Query(0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> dict[str, object]:
    """Everything after `after`. With after=0 you get only the current position, not the whole history."""
    if after == 0:
        return {"events": [], "last_id": service.latest_id(db, user.id)}
    events = [service.as_dict(e) for e in service.after(db, user.id, after)]
    return {"events": events, "last_id": events[-1]["id"] if events else after}


@router.get("/events/stream")
async def stream(
    request: Request, after: int = Query(0, ge=0), user: User = Depends(current_user)
) -> StreamingResponse:
    """An event stream. Resumes from Last-Event-ID, or from `after` on a first connection; closes after a few minutes and the browser reconnects."""
    settings = get_settings()
    owner_id = user.id
    header = request.headers.get("last-event-id", "")
    last_id = int(header) if header.isdigit() else after or await run_in_threadpool(_start, owner_id)

    async def events() -> AsyncIterator[str]:
        nonlocal last_id
        yield f"retry: 3000\nid: {last_id}\nevent: ready\ndata: {{}}\n\n"
        until = time.monotonic() + settings.events_stream_seconds
        quiet = 0.0
        while time.monotonic() < until:
            if await request.is_disconnected():
                return
            batch = await run_in_threadpool(_read, owner_id, last_id)
            for e in batch:
                last_id = int(str(e["id"]))
                yield f"id: {last_id}\nevent: change\ndata: {json.dumps(e)}\n\n"
            quiet = 0.0 if batch else quiet + settings.events_poll_seconds
            if quiet >= 15:
                yield ": still here\n\n"  # keeps proxies from closing an idle connection
                quiet = 0.0
            await asyncio.sleep(settings.events_poll_seconds)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

"""Refuse oversized requests before a route or the multipart parser reads them.

Multipart requests may carry the upload limit plus room for the form; everything else is capped at
MAX_REQUEST_BODY_KB. A body without Content-Length is counted as it arrives.
"""

import json
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

FORM_OVERHEAD_BYTES = 64 * 1024
# The one upload route with a larger limit (MAX_ARCHIVE_MB): LinkedIn data archives.
ARCHIVE_PATH = "/api/v1/archive-imports"


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope["headers"]}
        s = get_settings()
        max_mb = s.max_upload_mb
        if headers.get(b"content-type", b"").lower().startswith(b"multipart/"):
            if scope.get("path") == ARCHIVE_PATH:
                max_mb = s.max_archive_mb
            limit = max_mb * 1024 * 1024 + FORM_OVERHEAD_BYTES
        else:
            limit = s.max_request_body_kb * 1024

        declared = headers.get(b"content-length")
        if declared is not None:
            if not declared.isdigit() or int(declared) > limit:
                await _refuse(scope, send, max_mb)
                return
            await self.app(scope, receive, send)
            return

        held: list[Message] = []
        size = 0
        while True:
            message = await receive()
            held.append(message)
            if message["type"] != "http.request":
                break
            size += len(message.get("body", b""))
            if size > limit:
                await _refuse(scope, send, max_mb)
                return
            if not message.get("more_body", False):
                break

        async def replay() -> Message:
            return held.pop(0) if held else await receive()

        await self.app(scope, replay, send)


async def _refuse(scope: Scope, send: Send, max_mb: int) -> None:
    state = scope.get("state") or {}
    request_id = state.get("request_id") or uuid.uuid4().hex
    body = json.dumps(
        {
            "error": {
                "code": "request.too_large",
                "message": f"That request is too large. Files can be at most {max_mb} MB.",
                "details": {"limit_mb": max_mb},
                "request_id": request_id,
            }
        }
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"x-request-id", request_id.encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})

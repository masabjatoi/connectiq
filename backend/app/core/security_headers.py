"""Security headers on every API response, and the CSRF header check for state-changing requests."""

import json
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
]

CSRF_HEADER = b"x-requested-with"
CSRF_VALUE = b"connectiq"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def stamp(message: Message) -> None:
            if message["type"] == "http.response.start":
                existing = {h[0].lower() for h in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [
                    h for h in HEADERS if h[0] not in existing
                ]
            await send(message)

        await self.app(scope, receive, stamp)


class CsrfHeaderMiddleware:
    """State-changing API calls must carry `X-Requested-With: ConnectIQ`.

    Browsers can't add a custom header to a cross-site form or image request, and no other origin is
    allowed by CORS, so this blocks cross-site request forgery even if a browser ignores SameSite.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in UNSAFE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope["headers"]}
        if headers.get(CSRF_HEADER, b"").lower() == CSRF_VALUE:
            await self.app(scope, receive, send)
            return
        request_id = (scope.get("state") or {}).get("request_id") or uuid.uuid4().hex
        body = json.dumps(
            {
                "error": {
                    "code": "request.missing_csrf_header",
                    "message": "This request was refused. Reload the page and try again.",
                    "details": {},
                    "request_id": request_id,
                }
            }
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [(b"content-type", b"application/json"), (b"x-request-id", request_id.encode())],
            }
        )
        await send({"type": "http.response.body", "body": body})

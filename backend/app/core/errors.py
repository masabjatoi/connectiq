"""The error envelope and domain errors.

Every error answer has the same shape: {"error": {"code", "message", "details", "request_id"}}.
`message` is fixed text written here or in a service. It never contains values from a user's file.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger
from app.core.request_context import clean_request_id, get_request_id

log = get_logger(__name__)


class AppError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404


class AuthenticationError(AppError):
    status_code = 401


class PermissionDeniedError(AppError):
    status_code = 403


class ConflictError(AppError):
    status_code = 409


class UnprocessableError(AppError):
    status_code = 422


class RateLimitedError(AppError):
    status_code = 429

    def __init__(self, code: str, message: str, *, retry_after: int) -> None:
        super().__init__(code, message)
        self.retry_after = max(1, retry_after)


def not_found() -> NotFoundError:
    return NotFoundError("resource.not_found", "We couldn't find that.")


def _request_id(request: Request) -> str:
    return (
        get_request_id()
        or getattr(request.state, "request_id", "")
        or clean_request_id(request.headers.get("X-Request-ID"))
    )


def envelope(
    request: Request,
    code: str,
    message: str,
    status: int,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = _request_id(request)
    body = {"error": {"code": code, "message": message, "details": details or {}, "request_id": request_id}}
    return JSONResponse(body, status_code=status, headers={"X-Request-ID": request_id, **(headers or {})})


# Pydantic error types whose built-in message is safe to show (it never echoes the input).
_SAFE_TYPES = {
    "missing",
    "string_too_short",
    "string_too_long",
    "value_error",
    "enum",
    "literal_error",
    "int_parsing",
    "bool_parsing",
    "date_from_datetime_parsing",
    "date_parsing",
    "greater_than_equal",
    "less_than_equal",
    "list_type",
    "string_pattern_mismatch",
    "uuid_parsing",
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry_after)} if isinstance(exc, RateLimitedError) else None
        return envelope(request, exc.code, exc.message, exc.status_code, exc.details, headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields: list[str] = []
        messages: dict[str, str] = {}
        for e in exc.errors():
            loc = ".".join(str(p) for p in e["loc"] if p not in ("body", "query"))
            fields.append(loc)
            if e["type"] in _SAFE_TYPES:
                messages.setdefault(loc, str(e["msg"]))
        message = next(iter(messages.values()), "The request was not valid.")
        return envelope(request, "request.invalid", message, 422, {"fields": fields, "messages": messages})

    @app.exception_handler(DataError)
    async def _data_error(request: Request, exc: DataError) -> JSONResponse:
        return envelope(request, "request.invalid", "The request contained a value we can't accept.", 422)

    @app.exception_handler(OperationalError)
    async def _database(request: Request, exc: OperationalError) -> JSONResponse:
        if getattr(exc.orig, "sqlstate", None) == "57014":  # statement timeout
            return envelope(
                request,
                "server.busy",
                "That took too long. Narrow the filters and try again.",
                503,
                headers={"Retry-After": "5"},
            )
        log.error("database.unavailable", error_type=type(exc).__name__)
        return envelope(request, "server.unavailable", "The service is temporarily unavailable.", 503)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return envelope(
            request, f"http.{exc.status_code}", "The request could not be completed.", exc.status_code
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.error("request.unhandled_error", error_type=type(exc).__name__)
        return envelope(request, "server.error", "Something went wrong on our side.", 500)

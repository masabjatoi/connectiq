"""Engine, sessions and the unit of work.

Web requests: one session per request, committed by `UnitOfWorkMiddleware` *before* the response starts,
so a client never sees a success answer before its data is saved. 4xx/5xx answers roll back.
Workers and scripts: `unit_of_work()`.
"""

from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Any

import anyio
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(
        s.database_url, pool_pre_ping=True, pool_size=s.db_pool_size, max_overflow=s.db_max_overflow
    )


@lru_cache
def _factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def new_session() -> Session:
    return _factory()()


def _limit_statements(session: Session, transaction: Any, connection: Any) -> None:
    """Web requests only; the worker legitimately runs longer statements."""
    millis = get_settings().db_statement_timeout_ms
    if millis:
        connection.execute(text(f"SET LOCAL statement_timeout = {int(millis)}"))


@contextmanager
def unit_of_work() -> Iterator[Session]:
    """One transaction: commit on success, roll back on error."""
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


_holder: ContextVar[MutableMapping[str, Any] | None] = ContextVar("uow_holder", default=None)


def get_session() -> Session:
    """FastAPI dependency: the request's session, created on first use."""
    holder = _holder.get()
    if holder is None:
        return new_session()
    if holder.get("session") is None:
        session = new_session()
        event.listen(session, "after_begin", _limit_statements)
        holder["session"] = session
    found: Session = holder["session"]
    return found


def _finish(holder: MutableMapping[str, Any], *, commit: bool) -> None:
    session: Session | None = holder.pop("session", None)
    if session is None:
        return
    try:
        if commit:
            session.commit()
        else:
            session.rollback()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


class UnitOfWorkMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        holder: dict[str, Any] = {}
        token = _holder.set(holder)

        async def send_after_commit(message: Message) -> None:
            if message["type"] == "http.response.start":
                status = message["status"]
                await anyio.to_thread.run_sync(lambda: _finish(holder, commit=status < 400))
            await send(message)

        try:
            await self.app(scope, receive, send_after_commit)
        finally:
            await anyio.to_thread.run_sync(lambda: _finish(holder, commit=False))
            _holder.reset(token)

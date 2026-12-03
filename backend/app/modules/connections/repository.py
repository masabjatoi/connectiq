"""Results queries. Always scoped to the owner and to one job."""

import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, Sort, paginate
from app.modules.connections.filters import ConnectionFilters, escape_like
from app.modules.connections.models import Connection, RowIssue
from app.modules.connections.normalize import company_key

SORT_COLUMNS: dict[str, Any] = {
    "name": func.lower(Connection.full_name),
    "company": func.lower(Connection.company),
    "position": func.lower(Connection.position),
    "connected_on": Connection.connected_on,
    "row_number": Connection.row_number,
}
SORT_KEYS = tuple(SORT_COLUMNS)

_MISSING_COLUMNS = {
    "company": Connection.company,
    "position": Connection.position,
    "email": Connection.email,
    "profile_url": Connection.profile_url,
}


class ConnectionRepository:
    def __init__(self, session: Session, owner_id: uuid.UUID) -> None:
        self.session = session
        self.owner_id = owner_id

    def _base(self, job_id: uuid.UUID) -> Select[Any]:
        return select(Connection).where(Connection.owner_id == self.owner_id, Connection.job_id == job_id)

    def filtered(self, job_id: uuid.UUID, f: ConnectionFilters) -> Select[Any]:
        stmt = self._base(job_id)
        if f.categories:
            stmt = stmt.where(Connection.categories.overlap(f.categories))
        if f.q:
            stmt = stmt.where(Connection.search_text.like(f"%{escape_like(f.q.lower())}%", escape="\\"))
        if f.company:
            stmt = stmt.where(
                func.lower(Connection.company).like(f"%{escape_like(f.company.lower())}%", escape="\\")
            )
        if f.company_is:
            stmt = stmt.where(Connection.company_key == company_key(f.company_is))
        if f.seniority:
            stmt = stmt.where(Connection.seniority.in_(f.seniority))
        if f.connected_from:
            stmt = stmt.where(Connection.connected_on >= f.connected_from)
        if f.connected_to:
            stmt = stmt.where(Connection.connected_on <= f.connected_to)
        if f.has_email is True:
            stmt = stmt.where(Connection.email.is_not(None))
        elif f.has_email is False:
            stmt = stmt.where(Connection.email.is_(None))
        if f.missing:
            stmt = stmt.where(or_(*(_MISSING_COLUMNS[m].is_(None) for m in f.missing)))
        return stmt

    def page(
        self, job_id: uuid.UUID, f: ConnectionFilters, params: PageParams, sort: Sort
    ) -> tuple[list[Connection], int]:
        order = sort.clauses(SORT_COLUMNS, [Connection.row_number], Connection.id)
        return paginate(self.session, self.filtered(job_id, f), params, order)

    def stream(self, job_id: uuid.UUID, f: ConnectionFilters, sort: Sort, limit: int) -> Iterator[Connection]:
        order = sort.clauses(SORT_COLUMNS, [Connection.row_number], Connection.id)
        stmt = self.filtered(job_id, f).order_by(*order).limit(limit).execution_options(yield_per=1000)
        yield from self.session.scalars(stmt)

    def issues(
        self, job_id: uuid.UUID, params: PageParams, severity: str | None
    ) -> tuple[list[RowIssue], int]:
        stmt = select(RowIssue).where(and_(RowIssue.owner_id == self.owner_id, RowIssue.job_id == job_id))
        if severity:
            stmt = stmt.where(RowIssue.severity == severity)
        return paginate(self.session, stmt, params, [RowIssue.row_number, RowIssue.id])

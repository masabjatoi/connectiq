"""Results queries. Always scoped to the owner and to one job."""

import uuid
from collections.abc import Iterator
from datetime import date
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core import countries
from app.core.pagination import PageParams, Sort, paginate
from app.modules.connections.filters import ConnectionFilters, escape_like
from app.modules.connections.models import Connection, RowIssue
from app.modules.connections.normalize import company_key
from app.modules.contacts.models import Contact
from app.modules.people.models import DEFAULT_STATUS, Person

SORT_COLUMNS: dict[str, Any] = {
    "name": func.lower(Connection.full_name),
    "company": func.lower(Connection.company),
    "position": func.lower(Connection.position),
    "connected_on": Connection.connected_on,
    "row_number": Connection.row_number,
    # Saved details (Phase 5): these sort keys join the person records.
    "follow_up": Person.next_follow_up,
    "last_contacted": Person.last_contacted_on,
    "score": Person.score,
}
SORT_KEYS = tuple(SORT_COLUMNS)
PEOPLE_SORT_KEYS = frozenset({"follow_up", "last_contacted", "score"})
_CLOSED = ("not_interested", "do_not_contact")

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

    def filtered(self, job_id: uuid.UUID, f: ConnectionFilters, *, join_people: bool = False) -> Select[Any]:
        stmt = self._base(job_id)
        if join_people or f.uses_people:
            stmt = stmt.outerjoin(
                Person, and_(Person.owner_id == self.owner_id, Person.profile_key == Connection.profile_key)
            )
            stmt = self._people(stmt, f)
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

    @staticmethod
    def _people(stmt: Select[Any], f: ConnectionFilters) -> Select[Any]:
        """Filters on saved details. The statement already outer-joins `Person` (None: nothing saved)."""
        if f.status:
            matches = [Person.status.in_(f.status)]
            if DEFAULT_STATUS in f.status:
                matches.append(Person.id.is_(None))
            stmt = stmt.where(or_(*matches))
        if f.country:
            # The person's resolved country (imports, lookups, your edits), or the one saved on them by hand.
            names = [countries.normalize(c) or c for c in f.country]
            located = select(Contact.id).where(Contact.country.in_(names))  # contact_id is already yours
            stmt = stmt.where(
                or_(
                    Connection.contact_id.in_(located),
                    func.lower(Person.country).in_([n.lower() for n in names]),
                )
            )
        if f.tags:
            wanted = [t.lower() for t in f.tags]
            tag = func.unnest(Person.tags).column_valued("tag")
            stmt = stmt.where(select(tag).where(func.lower(tag).in_(wanted)).exists())
        if f.follow_up_due is True:
            stmt = stmt.where(Person.next_follow_up <= date.today(), Person.status.not_in(_CLOSED))
        elif f.follow_up_due is False:
            stmt = stmt.where(
                or_(
                    Person.next_follow_up.is_(None),
                    Person.next_follow_up > date.today(),
                    Person.status.in_(_CLOSED),
                )
            )
        if f.has_notes is True:
            stmt = stmt.where(Person.notes.is_not(None))
        elif f.has_notes is False:
            stmt = stmt.where(Person.notes.is_(None))
        return stmt

    def page(
        self, job_id: uuid.UUID, f: ConnectionFilters, params: PageParams, sort: Sort
    ) -> tuple[list[Connection], int]:
        order = sort.clauses(SORT_COLUMNS, [Connection.row_number], Connection.id)
        stmt = self.filtered(job_id, f, join_people=sort.key in PEOPLE_SORT_KEYS)
        return paginate(self.session, stmt, params, order)

    def stream(self, job_id: uuid.UUID, f: ConnectionFilters, sort: Sort, limit: int) -> Iterator[Connection]:
        order = sort.clauses(SORT_COLUMNS, [Connection.row_number], Connection.id)
        stmt = self.filtered(job_id, f, join_people=sort.key in PEOPLE_SORT_KEYS)
        yield from self.session.scalars(stmt.order_by(*order).limit(limit).execution_options(yield_per=1000))

    def issues(
        self, job_id: uuid.UUID, params: PageParams, severity: str | None
    ) -> tuple[list[RowIssue], int]:
        stmt = select(RowIssue).where(and_(RowIssue.owner_id == self.owner_id, RowIssue.job_id == job_id))
        if severity:
            stmt = stmt.where(RowIssue.severity == severity)
        return paginate(self.session, stmt, params, [RowIssue.row_number, RowIssue.id])

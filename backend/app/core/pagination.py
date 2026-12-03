"""The one way a list endpoint pages and sorts.

Sort keys come from an allow-list per route (never a column name from the request), and every order ends
with the primary key so no row appears on two pages or on none.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import UnprocessableError

SortOrder = Literal["asc", "desc"]


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


@dataclass(frozen=True)
class PageParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def page_params(default: int = 50) -> Callable[..., PageParams]:
    def dependency(
        page: int = Query(1, ge=1, le=100_000),
        page_size: int = Query(default, ge=1, le=500),
    ) -> PageParams:
        return PageParams(page, min(page_size, get_settings().max_page_size))

    return dependency


@dataclass(frozen=True)
class Sort:
    key: str | None
    order: SortOrder

    def clauses(self, columns: Mapping[str, Any], default: Sequence[Any], tie: Any) -> list[Any]:
        if self.key is None:
            return [*default, tie]
        column = columns[self.key]
        ordered = column.desc() if self.order == "desc" else column.asc()
        return [ordered.nulls_last(), tie.desc() if self.order == "desc" else tie.asc()]


def sort_params(*keys: str) -> Callable[..., Sort]:
    def dependency(
        sort: str | None = Query(None, max_length=40, description="One of: " + ", ".join(keys)),
        order: SortOrder = Query("asc"),
    ) -> Sort:
        if sort is not None and sort not in keys:
            raise UnprocessableError(
                "request.invalid_sort", "That list can't be sorted that way.", details={"allowed": list(keys)}
            )
        return Sort(sort, order)

    return dependency


def count(session: Session, stmt: Select[Any]) -> int:
    return int(session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)


def paginate(
    session: Session, stmt: Select[Any], params: PageParams, order_by: Sequence[Any]
) -> tuple[list[Any], int]:
    total = count(session, stmt)
    rows = session.scalars(stmt.order_by(*order_by).limit(params.page_size).offset(params.offset))
    return list(rows), total

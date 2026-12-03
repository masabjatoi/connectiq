"""Data ownership. Every owned table is read and written through a repository bound to one user.

Queries filter on `owner_id` in SQL. A record that belongs to someone else is reported as not found (404),
so its existence is never revealed.
"""

import uuid
from collections.abc import Sequence
from typing import Any, ClassVar

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.errors import not_found


class OwnedRepository[T]:
    model: ClassVar[type[Any]]

    def __init__(self, session: Session, owner_id: uuid.UUID) -> None:
        self.session = session
        self.owner_id = owner_id

    def _select(self) -> Select[Any]:
        return select(self.model).where(self.model.owner_id == self.owner_id)

    def get(self, entity_id: uuid.UUID, *, for_update: bool = False) -> T:
        stmt = self._select().where(self.model.id == entity_id)
        if for_update:
            stmt = stmt.with_for_update()
        found = self.session.scalars(stmt).first()
        if found is None:
            raise not_found()
        return found  # type: ignore[no-any-return]

    def find(self, entity_id: uuid.UUID) -> T | None:
        found: T | None = self.session.scalars(self._select().where(self.model.id == entity_id)).first()
        return found

    def add(self, entity: T) -> T:
        entity.owner_id = self.owner_id  # type: ignore[attr-defined]
        self.session.add(entity)
        return entity

    def list_newest(self, *, limit: int, offset: int) -> Sequence[T]:
        return self.session.scalars(
            self._select().order_by(self.model.id.desc()).limit(limit).offset(offset)
        ).all()

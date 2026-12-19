"""Write audit entries. Call from services, inside the transaction that makes the change."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.request_context import get_request_id
from app.modules.audit.models import AuditLog


def record(
    db: Session,
    owner_id: uuid.UUID,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    changes: dict[str, Any] | None = None,
    *,
    actor: str = "user",
) -> None:
    db.add(
        AuditLog(
            owner_id=owner_id,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            changes=changes or {},
            request_id=get_request_id() or None,
        )
    )


def for_entity(
    db: Session, owner_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID, limit: int = 100
) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(
                AuditLog.owner_id == owner_id,
                AuditLog.entity_type == entity_type,
                AuditLog.entity_id == entity_id,
            )
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
        )
    )

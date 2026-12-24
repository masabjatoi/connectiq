"""Things that happened in your account, in order, so open pages and the browser extension update without a refresh.

Each row is a fact about ConnectIQ's own records (a post published, an import finished, a follow-up done), never
data claimed to come live from LinkedIn. The id is a sequence: a client asks for everything after the last id it
saw, which makes delivery resumable and lets a reconnecting page catch up.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Index, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

KINDS = (
    "publication.scheduled",
    "publication.publishing",
    "publication.published",
    "publication.failed",
    "publication.needs_check",
    "publication.cancelled",
    "linkedin.connected",
    "linkedin.disconnected",
    "linkedin.expired",
    "linkedin.checked",
    "import.completed",
    "import.failed",
    "activity.completed",
    "activity.saved",
    "outreach.updated",
    "contact.updated",
    "content.updated",
    "extension.paired",
    "extension.revoked",
)


class AppEvent(Base):
    __tablename__ = "app_events"
    __table_args__ = (Index("ix_app_events_owner_id_seq", "owner_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

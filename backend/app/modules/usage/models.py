"""AI and web-search usage (Phase 10): one row per model call or search, for the usage and cost page.

Rows hold counts only: never the prompt, the answer or the search query.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin

FEATURES = ("chat", "research", "content", "enrichment")
KINDS = ("model", "search", "profile", "post")


class UsageEvent(IdMixin, Base):
    __tablename__ = "usage_events"
    __table_args__ = (
        CheckConstraint(f"feature in ({', '.join(repr(f) for f in FEATURES)})", name="feature"),
        CheckConstraint(f"kind in ({', '.join(repr(k) for k in KINDS)})", name="kind"),
        CheckConstraint("input_tokens >= 0 and output_tokens >= 0", name="tokens"),
        Index("ix_usage_events_owner_created", "owner_id", "created_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    feature: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ok: Mapped[bool] = mapped_column(default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

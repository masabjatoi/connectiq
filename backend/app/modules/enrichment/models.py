"""Company intelligence with provenance, and background enrichment runs.

`company_facts` works like `contact_facts`: every value about a company field (industry, headquarters country,
website, size, description) is a fact with its source, status, confidence and evidence, never an edit. The company
shows the resolved value; a value you entered always wins, and a model's answer is only ever `inferred`.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin
from app.modules.contacts.models import FACT_STATUSES, SOURCES

COMPANY_FIELDS = ("industry", "hq_country", "website", "size_band", "description")
RUN_KINDS = ("company_research", "profile_lookup", "saved_posts", "founder_research", "founder_discovery")
RUN_STATUSES = ("queued", "processing", "completed", "failed", "stopped")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class CompanyFact(IdMixin, Base):
    """One value asserted about one field of a company. Never edited: a newer fact supersedes it."""

    __tablename__ = "company_facts"
    __table_args__ = (
        CheckConstraint(_in("field", COMPANY_FIELDS), name="field"),
        CheckConstraint(_in("status", FACT_STATUSES), name="status"),
        CheckConstraint(_in("source", SOURCES), name="source"),
        CheckConstraint("confidence is null or (confidence >= 0 and confidence <= 1)", name="confidence"),
        CheckConstraint(
            "source not in ('inference', 'llm') or status = 'inferred'", name="guess_is_inferred"
        ),
        CheckConstraint("status = 'unknown' or value is not null", name="value"),
        Index(
            "ix_company_facts_current", "company_id", "field", postgresql_where=text("superseded_at IS NULL")
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    field: Mapped[str] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence.id", ondelete="SET NULL"), index=True
    )
    note: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text, default="user", server_default="user")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EnrichmentRun(IdMixin, Base):
    """A background run (company research, profile lookup, saved posts): what it works through, how far it got, why it stopped."""

    __tablename__ = "enrichment_runs"
    __table_args__ = (
        CheckConstraint(_in("kind", RUN_KINDS), name="kind"),
        CheckConstraint(_in("status", RUN_STATUSES), name="status"),
        Index("ix_enrichment_runs_owner_created", "owner_id", "created_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text, default="company_research", server_default="company_research")
    status: Mapped[str] = mapped_column(Text, default="queued", server_default="queued")
    use_web: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # The companies, contacts (profile lookup) or saved items (saved posts) the run works through, in order.
    item_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    processed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    unknown: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    model_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    searches: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)  # fixed text, never provider output
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

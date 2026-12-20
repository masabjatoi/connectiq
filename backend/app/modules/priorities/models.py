"""Daily objectives and objective-specific, explainable contact scores (Phase 8).

- `daily_objectives`: what you want to achieve on a given day (one row per day), with your preferences.
- `scoring_models`: the weights used to score one objective, versioned. A stored version is never edited;
  new weights make a new version, so every score can be traced to the exact weights that produced it.
- `score_runs`: one scoring pass for one model with one set of preferences, with its counts.
- `contact_scores`: one score of one contact by one model, with its dimensions, the factors for and against,
  what was missing, confidence, a recommended next step and a hash of its inputs. A contact has at most one
  current score per model; older ones stay as history. A contact whose inputs haven't changed isn't rescored.

Scores rank people for an objective. They are not probabilities of a job, a referral or a reply.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

CONFIDENCES = ("low", "medium", "high")
WORK_ARRANGEMENTS = ("remote", "hybrid", "on_site", "any")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class DailyObjective(IdMixin, TimestampMixin, Base):
    __tablename__ = "daily_objectives"
    __table_args__ = (
        UniqueConstraint("owner_id", "for_date", name="uq_daily_objectives_owner_for_date"),
        CheckConstraint(
            "secondary_objective is null or secondary_objective <> primary_objective",
            name="distinct_objectives",
        ),
        CheckConstraint(
            f"work_arrangement is null or {_in('work_arrangement', WORK_ARRANGEMENTS)}",
            name="work_arrangement",
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    for_date: Mapped[date] = mapped_column(Date)
    # Objective keys come from the catalog in objectives.py; the API validates them, so the catalog can grow
    # without a migration.
    primary_objective: Mapped[str] = mapped_column(Text)
    secondary_objective: Mapped[str | None] = mapped_column(Text)
    countries: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    industries: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    company_types: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    work_arrangement: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)


class ScoringModel(IdMixin, Base):
    __tablename__ = "scoring_models"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "objective_key", "version", name="uq_scoring_models_owner_objective_version"
        ),
        CheckConstraint("version >= 1", name="version"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    objective_key: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    weights: Mapped[dict[str, Any]] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ScoreRun(IdMixin, Base):
    __tablename__ = "score_runs"

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scoring_models.id", ondelete="CASCADE"), index=True
    )
    daily_objective_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("daily_objectives.id", ondelete="SET NULL"), index=True
    )
    engine_version: Mapped[int] = mapped_column(Integer)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB)
    candidates: Mapped[int] = mapped_column(Integer, default=0)
    rescored: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    dropped: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ContactScore(IdMixin, Base):
    __tablename__ = "contact_scores"
    __table_args__ = (
        CheckConstraint("score between 0 and 100", name="score"),
        CheckConstraint(_in("confidence", CONFIDENCES), name="confidence"),
        # At most one current score per contact and model.
        Index(
            "uq_contact_scores_current",
            "contact_id",
            "model_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        # The ranking: a model's current scores, best first.
        Index(
            "ix_contact_scores_ranking",
            "owner_id",
            "model_id",
            text("score DESC"),
            postgresql_where=text("is_current"),
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scoring_models.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("score_runs.id", ondelete="SET NULL"), index=True
    )
    score: Mapped[int] = mapped_column(SmallInteger)
    dimensions: Mapped[dict[str, int]] = mapped_column(JSONB)
    factors: Mapped[dict[str, Any]] = mapped_column(JSONB)
    missing: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    confidence: Mapped[str] = mapped_column(Text)
    recommended_action: Mapped[str] = mapped_column(Text)
    inputs_hash: Mapped[str] = mapped_column(Text)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RankingFeedback(IdMixin, TimestampMixin, Base):
    """Your judgment of a suggestion for an objective: was this person worth contacting for it? Used to measure the
    rankings (precision and NDCG at 10 and 20) against what you actually think, not against the scores themselves.
    One judgment per objective and person; changing your mind updates it."""

    __tablename__ = "ranking_feedback"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "objective_key", "contact_id", name="uq_ranking_feedback_owner_objective_contact"
        ),
        CheckConstraint("label in ('relevant', 'not_relevant')", name="label"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    objective_key: Mapped[str] = mapped_column(Text)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(Text)
    # The suggestion as it was when you judged it, for comparing model versions later.
    model_version: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[int | None] = mapped_column(SmallInteger)

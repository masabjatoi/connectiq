"""Phase 8: daily objectives and objective-specific, explainable contact scores.

Adds daily objectives (one per owner and day), versioned scoring models, scoring runs and contact scores (at most
one current score per contact and model; older ones kept as history). New tables only: no existing data changes.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _owner(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["owner_id"], ["users.id"], name=op.f(f"fk_{table}_owner_id_users"), ondelete="CASCADE"
    )


def _text_array(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "daily_objectives",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("for_date", sa.Date(), nullable=False),
        sa.Column("primary_objective", sa.Text(), nullable=False),
        sa.Column("secondary_objective", sa.Text(), nullable=True),
        _text_array("countries"),
        _text_array("industries"),
        _text_array("company_types"),
        sa.Column("work_arrangement", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "secondary_objective is null or secondary_objective <> primary_objective",
            name=op.f("ck_daily_objectives_distinct_objectives"),
        ),
        sa.CheckConstraint(
            "work_arrangement is null or work_arrangement in ('remote', 'hybrid', 'on_site', 'any')",
            name=op.f("ck_daily_objectives_work_arrangement"),
        ),
        _owner("daily_objectives"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_daily_objectives")),
        sa.UniqueConstraint("owner_id", "for_date", name="uq_daily_objectives_owner_for_date"),
    )

    op.create_table(
        "scoring_models",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("objective_key", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("weights", postgresql.JSONB(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("version >= 1", name=op.f("ck_scoring_models_version")),
        _owner("scoring_models"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scoring_models")),
        sa.UniqueConstraint(
            "owner_id", "objective_key", "version", name="uq_scoring_models_owner_objective_version"
        ),
    )

    op.create_table(
        "score_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("daily_objective_id", sa.Uuid(), nullable=True),
        sa.Column("engine_version", sa.Integer(), nullable=False),
        sa.Column("preferences", postgresql.JSONB(), nullable=False),
        sa.Column("candidates", sa.Integer(), nullable=False),
        sa.Column("rescored", sa.Integer(), nullable=False),
        sa.Column("unchanged", sa.Integer(), nullable=False),
        sa.Column("dropped", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        _owner("score_runs"),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["scoring_models.id"],
            name=op.f("fk_score_runs_model_id_scoring_models"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["daily_objective_id"],
            ["daily_objectives.id"],
            name=op.f("fk_score_runs_daily_objective_id_daily_objectives"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_score_runs")),
    )
    op.create_index(op.f("ix_score_runs_owner_id"), "score_runs", ["owner_id"])
    op.create_index(op.f("ix_score_runs_model_id"), "score_runs", ["model_id"])
    op.create_index(op.f("ix_score_runs_daily_objective_id"), "score_runs", ["daily_objective_id"])

    op.create_table(
        "contact_scores",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("dimensions", postgresql.JSONB(), nullable=False),
        sa.Column("factors", postgresql.JSONB(), nullable=False),
        _text_array("missing"),
        sa.Column("confidence", sa.Text(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("inputs_hash", sa.Text(), nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("score between 0 and 100", name=op.f("ck_contact_scores_score")),
        sa.CheckConstraint(
            "confidence in ('low', 'medium', 'high')", name=op.f("ck_contact_scores_confidence")
        ),
        _owner("contact_scores"),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_contact_scores_contact_id_contacts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["scoring_models.id"],
            name=op.f("fk_contact_scores_model_id_scoring_models"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["score_runs.id"],
            name=op.f("fk_contact_scores_run_id_score_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contact_scores")),
    )
    op.create_index(op.f("ix_contact_scores_owner_id"), "contact_scores", ["owner_id"])
    op.create_index(op.f("ix_contact_scores_contact_id"), "contact_scores", ["contact_id"])
    op.create_index(op.f("ix_contact_scores_model_id"), "contact_scores", ["model_id"])
    op.create_index(op.f("ix_contact_scores_run_id"), "contact_scores", ["run_id"])
    op.create_index(
        "uq_contact_scores_current",
        "contact_scores",
        ["contact_id", "model_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.create_index(
        "ix_contact_scores_ranking",
        "contact_scores",
        ["owner_id", "model_id", sa.text("score DESC")],
        postgresql_where=sa.text("is_current"),
    )


def downgrade() -> None:
    op.drop_table("contact_scores")
    op.drop_table("score_runs")
    op.drop_table("scoring_models")
    op.drop_table("daily_objectives")

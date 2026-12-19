"""Company research and country detection: company_facts (provenance for company fields, like contact_facts),
enrichment_runs (background research progress), companies.field_status and companies.researched_at, and the
"enrichment" feature for AI usage counts. Existing rows keep their values; nothing is filled in by this migration.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "enrichment_runs",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), server_default="company_research", nullable=False),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("use_web", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "company_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column("total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("processed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("updated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("unknown", sa.Integer(), server_default="0", nullable=False),
        sa.Column("model_calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("searches", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "summary", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("kind in ('company_research')", name=op.f("ck_enrichment_runs_kind")),
        sa.CheckConstraint(
            "status in ('queued', 'processing', 'completed', 'failed', 'stopped')",
            name=op.f("ck_enrichment_runs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_enrichment_runs_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_enrichment_runs")),
    )
    op.create_index(
        "ix_enrichment_runs_owner_created", "enrichment_runs", ["owner_id", "created_at"], unique=False
    )
    op.create_table(
        "company_facts",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=3, scale=2), nullable=True),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("actor", sa.Text(), server_default="user", nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "field in ('industry', 'hq_country', 'website', 'size_band', 'description')",
            name=op.f("ck_company_facts_field"),
        ),
        sa.CheckConstraint(
            "source in ('import', 'user_file', 'manual', 'inference', 'research', 'llm', 'provider', 'archive')",
            name=op.f("ck_company_facts_source"),
        ),
        sa.CheckConstraint(
            "source not in ('inference', 'llm') or status = 'inferred'",
            name=op.f("ck_company_facts_guess_is_inferred"),
        ),
        sa.CheckConstraint("status = 'unknown' or value is not null", name=op.f("ck_company_facts_value")),
        sa.CheckConstraint(
            "status in ('manually_verified', 'verified', 'unverified', 'inferred', 'unknown')",
            name=op.f("ck_company_facts_status"),
        ),
        sa.CheckConstraint(
            "confidence is null or (confidence >= 0 and confidence <= 1)",
            name=op.f("ck_company_facts_confidence"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_company_facts_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence.id"],
            name=op.f("fk_company_facts_evidence_id_evidence"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_company_facts_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_facts")),
    )
    op.create_index(
        "ix_company_facts_current",
        "company_facts",
        ["company_id", "field"],
        unique=False,
        postgresql_where=sa.text("superseded_at IS NULL"),
    )
    op.create_index(op.f("ix_company_facts_owner_id"), "company_facts", ["owner_id"], unique=False)
    op.add_column(
        "companies",
        sa.Column(
            "field_status",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.add_column("companies", sa.Column("researched_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("ck_usage_events_feature"), "usage_events", type_="check")
    op.create_check_constraint(
        op.f("ck_usage_events_feature"),
        "usage_events",
        "feature in ('chat', 'research', 'content', 'enrichment')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM usage_events WHERE feature = 'enrichment'")
    op.drop_constraint(op.f("ck_usage_events_feature"), "usage_events", type_="check")
    op.create_check_constraint(
        op.f("ck_usage_events_feature"), "usage_events", "feature in ('chat', 'research', 'content')"
    )
    op.drop_column("companies", "researched_at")
    op.drop_column("companies", "field_status")
    op.drop_index(op.f("ix_company_facts_owner_id"), table_name="company_facts")
    op.drop_index(
        "ix_company_facts_current",
        table_name="company_facts",
        postgresql_where=sa.text("superseded_at IS NULL"),
    )
    op.drop_table("company_facts")
    op.drop_index("ix_enrichment_runs_owner_created", table_name="enrichment_runs")
    op.drop_table("enrichment_runs")

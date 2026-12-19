"""Phase 10: opportunities and applications, resumes, saved items, AI usage, ranking feedback.

New tables: resume_versions, opportunities (with application fields), interview_stages, saved_items (saved posts and
research, linkable to a contact, company or opportunity), usage_events (counts only, never prompts or answers) and
ranking_feedback (your judgments, for measuring rankings). Adds outreach_records.opportunity_id (nullable).
No existing rows change.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "resume_versions",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("target_role", sa.Text(), nullable=True),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("source", sa.Text(), server_default="manual", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "source in ('manual', 'linkedin_archive', 'research')", name=op.f("ck_resume_versions_source")
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_resume_versions_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resume_versions")),
    )
    op.create_index(op.f("ix_resume_versions_owner_id"), "resume_versions", ["owner_id"], unique=False)
    op.create_index(
        "uq_resume_versions_owner_name",
        "resume_versions",
        ["owner_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "usage_events",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("feature", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ok", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "feature in ('chat', 'research', 'content')", name=op.f("ck_usage_events_feature")
        ),
        sa.CheckConstraint("kind in ('model', 'search')", name=op.f("ck_usage_events_kind")),
        sa.CheckConstraint("input_tokens >= 0 and output_tokens >= 0", name=op.f("ck_usage_events_tokens")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_usage_events_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_events")),
    )
    op.create_index("ix_usage_events_owner_created", "usage_events", ["owner_id", "created_at"], unique=False)
    op.create_table(
        "opportunities",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), server_default="job", nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("company_name", sa.Text(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("country", sa.Text(), nullable=True),
        sa.Column("work_arrangement", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("external_key", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default="saved", nullable=False),
        sa.Column("application_method", sa.Text(), nullable=True),
        sa.Column("resume_version_id", sa.Uuid(), nullable=True),
        sa.Column("discovered_on", sa.Date(), nullable=True),
        sa.Column("applied_on", sa.Date(), nullable=True),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("next_action", sa.Text(), nullable=True),
        sa.Column("next_action_on", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), server_default="manual", nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "application_method is null or application_method in ('linkedin_easy_apply', 'linkedin', 'company_site', 'email', 'referral', 'recruiter', 'other')",
            name=op.f("ck_opportunities_method"),
        ),
        sa.CheckConstraint(
            "kind in ('job', 'full_time', 'part_time', 'contract', 'freelance', 'consulting', 'collaboration', 'referral', 'other')",
            name=op.f("ck_opportunities_kind"),
        ),
        sa.CheckConstraint(
            "source in ('manual', 'linkedin_archive', 'research')", name=op.f("ck_opportunities_source")
        ),
        sa.CheckConstraint(
            "status in ('saved', 'interested', 'preparing', 'applied', 'interviewing', 'offer', 'accepted', 'rejected', 'withdrawn', 'archived')",
            name=op.f("ck_opportunities_status"),
        ),
        sa.CheckConstraint(
            "work_arrangement in ('remote', 'hybrid', 'onsite', 'unknown')",
            name=op.f("ck_opportunities_work_arrangement"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_opportunities_company_id_companies"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_opportunities_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_opportunities_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["resume_version_id"],
            ["resume_versions.id"],
            name=op.f("fk_opportunities_resume_version_id_resume_versions"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_opportunities")),
    )
    op.create_index(op.f("ix_opportunities_company_id"), "opportunities", ["company_id"], unique=False)
    op.create_index(op.f("ix_opportunities_contact_id"), "opportunities", ["contact_id"], unique=False)
    op.create_index(op.f("ix_opportunities_owner_id"), "opportunities", ["owner_id"], unique=False)
    op.create_index(
        "ix_opportunities_owner_next_action",
        "opportunities",
        ["owner_id", "next_action_on"],
        unique=False,
        postgresql_where=sa.text("next_action_on is not null"),
    )
    op.create_index("ix_opportunities_owner_status", "opportunities", ["owner_id", "status"], unique=False)
    op.create_index(
        op.f("ix_opportunities_resume_version_id"), "opportunities", ["resume_version_id"], unique=False
    )
    op.create_index(
        "uq_opportunities_owner_external",
        "opportunities",
        ["owner_id", "external_key"],
        unique=True,
        postgresql_where=sa.text("external_key is not null"),
    )
    op.create_table(
        "ranking_feedback",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("objective_key", sa.Text(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("model_version", sa.Integer(), nullable=True),
        sa.Column("score", sa.SmallInteger(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("label in ('relevant', 'not_relevant')", name=op.f("ck_ranking_feedback_label")),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_ranking_feedback_contact_id_contacts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_ranking_feedback_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ranking_feedback")),
        sa.UniqueConstraint(
            "owner_id", "objective_key", "contact_id", name="uq_ranking_feedback_owner_objective_contact"
        ),
    )
    op.create_index(op.f("ix_ranking_feedback_contact_id"), "ranking_feedback", ["contact_id"], unique=False)
    op.create_index(op.f("ix_ranking_feedback_owner_id"), "ranking_feedback", ["owner_id"], unique=False)
    op.create_table(
        "interview_stages",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("opportunity_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.Text(), server_default="scheduled", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "outcome in ('scheduled', 'waiting', 'passed', 'failed', 'cancelled')",
            name=op.f("ck_interview_stages_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["opportunity_id"],
            ["opportunities.id"],
            name=op.f("fk_interview_stages_opportunity_id_opportunities"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_interview_stages_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interview_stages")),
    )
    op.create_index(
        "ix_interview_stages_opportunity", "interview_stages", ["opportunity_id", "position"], unique=False
    )
    op.create_index(op.f("ix_interview_stages_owner_id"), "interview_stages", ["owner_id"], unique=False)
    op.create_table(
        "saved_items",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), server_default="post", nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("external_key", sa.Text(), nullable=True),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source", sa.Text(), server_default="manual", nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("opportunity_id", sa.Uuid(), nullable=True),
        sa.Column(
            "data", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "kind in ('post', 'article', 'job_post', 'research', 'note', 'other')",
            name=op.f("ck_saved_items_kind"),
        ),
        sa.CheckConstraint(
            "source in ('manual', 'linkedin_archive', 'research')", name=op.f("ck_saved_items_source")
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_saved_items_company_id_companies"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_saved_items_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["opportunity_id"],
            ["opportunities.id"],
            name=op.f("fk_saved_items_opportunity_id_opportunities"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_saved_items_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_items")),
    )
    op.create_index(op.f("ix_saved_items_company_id"), "saved_items", ["company_id"], unique=False)
    op.create_index(op.f("ix_saved_items_contact_id"), "saved_items", ["contact_id"], unique=False)
    op.create_index(op.f("ix_saved_items_opportunity_id"), "saved_items", ["opportunity_id"], unique=False)
    op.create_index(op.f("ix_saved_items_owner_id"), "saved_items", ["owner_id"], unique=False)
    op.create_index("ix_saved_items_owner_saved_at", "saved_items", ["owner_id", "saved_at"], unique=False)
    op.create_index(
        "uq_saved_items_owner_external",
        "saved_items",
        ["owner_id", "external_key"],
        unique=True,
        postgresql_where=sa.text("external_key is not null"),
    )
    op.add_column("outreach_records", sa.Column("opportunity_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_outreach_records_opportunity_id"), "outreach_records", ["opportunity_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_outreach_records_opportunity_id_opportunities"),
        "outreach_records",
        "opportunities",
        ["opportunity_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_outreach_records_opportunity_id_opportunities"), "outreach_records", type_="foreignkey"
    )
    op.drop_index(op.f("ix_outreach_records_opportunity_id"), table_name="outreach_records")
    op.drop_column("outreach_records", "opportunity_id")
    op.drop_index(
        "uq_saved_items_owner_external",
        table_name="saved_items",
        postgresql_where=sa.text("external_key is not null"),
    )
    op.drop_index("ix_saved_items_owner_saved_at", table_name="saved_items")
    op.drop_index(op.f("ix_saved_items_owner_id"), table_name="saved_items")
    op.drop_index(op.f("ix_saved_items_opportunity_id"), table_name="saved_items")
    op.drop_index(op.f("ix_saved_items_contact_id"), table_name="saved_items")
    op.drop_index(op.f("ix_saved_items_company_id"), table_name="saved_items")
    op.drop_table("saved_items")
    op.drop_index(op.f("ix_interview_stages_owner_id"), table_name="interview_stages")
    op.drop_index("ix_interview_stages_opportunity", table_name="interview_stages")
    op.drop_table("interview_stages")
    op.drop_index(op.f("ix_ranking_feedback_owner_id"), table_name="ranking_feedback")
    op.drop_index(op.f("ix_ranking_feedback_contact_id"), table_name="ranking_feedback")
    op.drop_table("ranking_feedback")
    op.drop_index(
        "uq_opportunities_owner_external",
        table_name="opportunities",
        postgresql_where=sa.text("external_key is not null"),
    )
    op.drop_index(op.f("ix_opportunities_resume_version_id"), table_name="opportunities")
    op.drop_index("ix_opportunities_owner_status", table_name="opportunities")
    op.drop_index(
        "ix_opportunities_owner_next_action",
        table_name="opportunities",
        postgresql_where=sa.text("next_action_on is not null"),
    )
    op.drop_index(op.f("ix_opportunities_owner_id"), table_name="opportunities")
    op.drop_index(op.f("ix_opportunities_contact_id"), table_name="opportunities")
    op.drop_index(op.f("ix_opportunities_company_id"), table_name="opportunities")
    op.drop_table("opportunities")
    op.drop_index("ix_usage_events_owner_created", table_name="usage_events")
    op.drop_table("usage_events")
    op.drop_index("uq_resume_versions_owner_name", table_name="resume_versions")
    op.drop_index(op.f("ix_resume_versions_owner_id"), table_name="resume_versions")
    op.drop_table("resume_versions")

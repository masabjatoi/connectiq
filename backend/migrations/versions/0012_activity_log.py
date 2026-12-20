"""Phase 11: activities (tasks, calls, meetings, recruiter conversations, referrals, networking, notes...).

One new table, activities, linkable to a contact, company, opportunity and outreach (each SET NULL on delete, so the
record of what you did survives). No existing table or row changes.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "activities",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("with_name", sa.Text(), nullable=True),
        sa.Column("direction", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("priority", sa.Text(), server_default="normal", nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("follow_up_on", sa.Date(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("opportunity_id", sa.Uuid(), nullable=True),
        sa.Column("outreach_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "direction is null or direction in ('outbound', 'inbound')", name=op.f("ck_activities_direction")
        ),
        sa.CheckConstraint(
            "kind in ('task', 'email', 'linkedin_dm', 'call', 'meeting', 'recruiter_conversation', 'referral', 'networking', 'research', 'note', 'other')",
            name=op.f("ck_activities_kind"),
        ),
        sa.CheckConstraint("priority in ('low', 'normal', 'high')", name=op.f("ck_activities_priority")),
        sa.CheckConstraint(
            "status in ('planned', 'in_progress', 'waiting', 'completed', 'rejected', 'archived')",
            name=op.f("ck_activities_status"),
        ),
        sa.CheckConstraint("length(title) between 1 and 300", name=op.f("ck_activities_title_length")),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_activities_company_id_companies"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_activities_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["opportunity_id"],
            ["opportunities.id"],
            name=op.f("fk_activities_opportunity_id_opportunities"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach_records.id"],
            name=op.f("fk_activities_outreach_id_outreach_records"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_activities_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_activities")),
    )
    op.create_index(op.f("ix_activities_company_id"), "activities", ["company_id"], unique=False)
    op.create_index(op.f("ix_activities_contact_id"), "activities", ["contact_id"], unique=False)
    op.create_index(op.f("ix_activities_opportunity_id"), "activities", ["opportunity_id"], unique=False)
    op.create_index(op.f("ix_activities_outreach_id"), "activities", ["outreach_id"], unique=False)
    op.create_index("ix_activities_owner_due", "activities", ["owner_id", "due_on"], unique=False)
    op.create_index("ix_activities_owner_follow_up", "activities", ["owner_id", "follow_up_on"], unique=False)
    op.create_index("ix_activities_owner_occurred", "activities", ["owner_id", "occurred_at"], unique=False)
    op.create_index("ix_activities_owner_status", "activities", ["owner_id", "status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_activities_owner_status", table_name="activities")
    op.drop_index("ix_activities_owner_occurred", table_name="activities")
    op.drop_index("ix_activities_owner_follow_up", table_name="activities")
    op.drop_index("ix_activities_owner_due", table_name="activities")
    op.drop_index(op.f("ix_activities_outreach_id"), table_name="activities")
    op.drop_index(op.f("ix_activities_opportunity_id"), table_name="activities")
    op.drop_index(op.f("ix_activities_contact_id"), table_name="activities")
    op.drop_index(op.f("ix_activities_company_id"), table_name="activities")
    op.drop_table("activities")

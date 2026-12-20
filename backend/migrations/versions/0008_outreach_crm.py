"""Phase 9: outreach CRM.

Adds outreach records (many per contact; status, purpose, channel, follow-up date and count, last contact and
response) and their message threads (drafts, approved drafts, messages you sent, replies you received; a message can
only be "sent" once approved). New tables only: no existing data changes.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    "not_contacted",
    "researching",
    "draft_ready",
    "awaiting_approval",
    "contacted",
    "awaiting_response",
    "replied",
    "interested",
    "not_interested",
    "follow_up_due",
    "meeting_scheduled",
    "opportunity_identified",
    "closed",
    "do_not_contact",
)
PURPOSES = ("job", "referral", "freelance", "consulting", "collaboration", "networking", "follow_up", "other")
CHANNELS = ("linkedin", "email", "call", "meeting", "other")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


def _timestamps() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "outreach_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("objective_key", sa.Text(), nullable=True),
        sa.Column("channel", sa.Text(), server_default="linkedin", nullable=False),
        sa.Column("status", sa.Text(), server_default="researching", nullable=False),
        sa.Column("next_follow_up_on", sa.Date(), nullable=True),
        sa.Column("follow_up_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_contacted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_response_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response", sa.Text(), server_default="none", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(_in("status", STATUSES), name=op.f("ck_outreach_records_status")),
        sa.CheckConstraint(_in("purpose", PURPOSES), name=op.f("ck_outreach_records_purpose")),
        sa.CheckConstraint(_in("channel", CHANNELS), name=op.f("ck_outreach_records_channel")),
        sa.CheckConstraint(
            _in("response", ("none", "positive", "neutral", "negative")),
            name=op.f("ck_outreach_records_response"),
        ),
        sa.CheckConstraint("follow_up_count >= 0", name=op.f("ck_outreach_records_follow_up_count")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_outreach_records_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_outreach_records_contact_id_contacts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outreach_records")),
    )
    op.create_index(op.f("ix_outreach_records_owner_id"), "outreach_records", ["owner_id"])
    op.create_index(op.f("ix_outreach_records_contact_id"), "outreach_records", ["contact_id"])
    op.create_index("ix_outreach_records_owner_status", "outreach_records", ["owner_id", "status"])
    op.create_index(
        "ix_outreach_records_owner_follow_up",
        "outreach_records",
        ["owner_id", "next_follow_up_on"],
        postgresql_where=sa.text("next_follow_up_on is not null"),
    )

    op.create_table(
        "outreach_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("outreach_id", sa.Uuid(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), server_default="manual", nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            _in("direction", ("outbound", "inbound")), name=op.f("ck_outreach_messages_direction")
        ),
        sa.CheckConstraint(_in("channel", CHANNELS), name=op.f("ck_outreach_messages_channel")),
        sa.CheckConstraint(
            _in("state", ("draft", "approved", "sent", "received")), name=op.f("ck_outreach_messages_state")
        ),
        sa.CheckConstraint(
            "(direction = 'outbound' and state in ('draft', 'approved', 'sent'))"
            " or (direction = 'inbound' and state = 'received')",
            name=op.f("ck_outreach_messages_direction_state"),
        ),
        sa.CheckConstraint(
            "state <> 'sent' or approved_at is not null",
            name=op.f("ck_outreach_messages_sent_needs_approval"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_outreach_messages_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach_records.id"],
            name=op.f("fk_outreach_messages_outreach_id_outreach_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outreach_messages")),
    )
    op.create_index(op.f("ix_outreach_messages_owner_id"), "outreach_messages", ["owner_id"])
    op.create_index("ix_outreach_messages_outreach", "outreach_messages", ["outreach_id", "created_at"])


def downgrade() -> None:
    op.drop_table("outreach_messages")
    op.drop_table("outreach_records")

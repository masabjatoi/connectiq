"""Phase 5: what the user knows about each person, and their contact history.

Adds `people` (country, location, status, score, tags, notes, next follow-up, last contacted; one row per owner and
profile key) and `contact_events`. Both are keyed by the normalized profile URL, not by a file, so they carry over to
every later LinkedIn export. Nothing existing changes.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    "not_contacted",
    "to_contact",
    "contacted",
    "replied",
    "in_conversation",
    "not_interested",
    "do_not_contact",
)
CHANNELS = ("linkedin", "email", "call", "meeting", "other")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.create_table(
        "people",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("profile_key", sa.Text(), nullable=False),
        sa.Column("country", sa.Text(), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default="not_contacted", nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=True),
        sa.Column("tags", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("next_follow_up", sa.Date(), nullable=True),
        sa.Column("last_contacted_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(_in("status", STATUSES), name=op.f("ck_people_status")),
        sa.CheckConstraint("score is null or (score >= 0 and score <= 100)", name=op.f("ck_people_score")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_people_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_people")),
        sa.UniqueConstraint("owner_id", "profile_key", name="uq_people_owner_key"),
    )
    op.create_index("ix_people_owner_status", "people", ["owner_id", "status"])
    op.create_index("ix_people_owner_follow_up", "people", ["owner_id", "next_follow_up"])
    op.create_table(
        "contact_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("profile_key", sa.Text(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(_in("channel", CHANNELS), name=op.f("ck_contact_events_channel")),
        sa.CheckConstraint("direction in ('outbound', 'inbound')", name=op.f("ck_contact_events_direction")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_contact_events_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contact_events")),
    )
    op.create_index(
        "ix_contact_events_owner_key", "contact_events", ["owner_id", "profile_key", "occurred_on"]
    )


def downgrade() -> None:
    op.drop_index("ix_contact_events_owner_key", table_name="contact_events")
    op.drop_table("contact_events")
    op.drop_index("ix_people_owner_follow_up", table_name="people")
    op.drop_index("ix_people_owner_status", table_name="people")
    op.drop_table("people")

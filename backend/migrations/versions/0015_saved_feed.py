"""Saved feed: what a saved LinkedIn post says and shows, and your reason for writing to someone again.

- saved_items gains body (the post's text) and content_status/content_checked_at (whether its content was
  collected); saved_media holds the post's pictures, so the page never loads anything from LinkedIn.
- outreach_records gains follow_up_reason: a follow-up now exists only when you set one, with a reason.
- enrichment_runs.kind gains 'saved_posts' and usage_events.kind gains 'post' (one per post collected).

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUNS, RUNS_BEFORE = (
    "'company_research', 'profile_lookup', 'saved_posts'",
    "'company_research', 'profile_lookup'",
)
USAGE, USAGE_BEFORE = "'model', 'search', 'profile', 'post'", "'model', 'search', 'profile'"


def _kinds(table: str, kinds: str) -> None:
    name = op.f(f"ck_{table}_kind")
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, f"kind in ({kinds})")


def upgrade() -> None:
    op.add_column("saved_items", sa.Column("body", sa.Text()))
    op.add_column("saved_items", sa.Column("content_status", sa.Text()))
    op.add_column("saved_items", sa.Column("content_checked_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        op.f("ck_saved_items_content_status"), "saved_items", "content_status in ('collected', 'unavailable')"
    )
    op.create_table(
        "saved_media",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("saved_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint("role in ('avatar', 'image', 'link')", name=op.f("ck_saved_media_role")),
        sa.UniqueConstraint("item_id", "role", "position", name="uq_saved_media_item_role_position"),
    )
    op.create_index(op.f("ix_saved_media_owner_id"), "saved_media", ["owner_id"])
    op.add_column("outreach_records", sa.Column("follow_up_reason", sa.Text()))
    _kinds("enrichment_runs", RUNS)
    _kinds("usage_events", USAGE)


def downgrade() -> None:
    op.execute("DELETE FROM usage_events WHERE kind = 'post'")
    op.execute("DELETE FROM enrichment_runs WHERE kind = 'saved_posts'")
    _kinds("usage_events", USAGE_BEFORE)
    _kinds("enrichment_runs", RUNS_BEFORE)
    op.drop_column("outreach_records", "follow_up_reason")
    op.drop_table("saved_media")
    op.drop_constraint(op.f("ck_saved_items_content_status"), "saved_items", type_="check")
    for column in ("content_checked_at", "content_status", "body"):
        op.drop_column("saved_items", column)

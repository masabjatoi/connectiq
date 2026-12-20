"""Phase 12: Content Studio. LinkedIn posts and the history of every version and status change.

Two new tables: content_posts and content_revisions (deleted with their post). No existing table or row changes.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = "'idea', 'draft', 'planned', 'ready_for_review', 'approved', 'published', 'archived'"
CATEGORIES = "'career_story', 'technical', 'lessons', 'industry', 'project', 'job_search', 'opinion', 'announcement', 'other'"
KINDS = "'created', 'edited', 'assistant', 'restored', 'status'"


def upgrade() -> None:
    op.create_table(
        "content_posts",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("category", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("planned_for", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_url", sa.Text(), nullable=True),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(f"status in ({STATUSES})", name=op.f("ck_content_posts_status")),
        sa.CheckConstraint(
            f"category is null or category in ({CATEGORIES})", name=op.f("ck_content_posts_category")
        ),
        sa.CheckConstraint("length(title) between 1 and 300", name=op.f("ck_content_posts_title_length")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_content_posts_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_posts")),
    )
    op.create_index("ix_content_posts_owner_status", "content_posts", ["owner_id", "status"])
    op.create_index("ix_content_posts_owner_planned", "content_posts", ["owner_id", "planned_for"])
    op.create_table(
        "content_revisions",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("from_status", sa.Text(), nullable=True),
        sa.Column("to_status", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(f"kind in ({KINDS})", name=op.f("ck_content_revisions_kind")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_content_revisions_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["content_posts.id"],
            name=op.f("fk_content_revisions_post_id_content_posts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_revisions")),
        sa.UniqueConstraint("post_id", "number", name="uq_content_revisions_post_number"),
    )
    op.create_index(op.f("ix_content_revisions_owner_id"), "content_revisions", ["owner_id"])
    op.create_index(op.f("ix_content_revisions_post_id"), "content_revisions", ["post_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_content_revisions_post_id"), table_name="content_revisions")
    op.drop_index(op.f("ix_content_revisions_owner_id"), table_name="content_revisions")
    op.drop_table("content_revisions")
    op.drop_index("ix_content_posts_owner_planned", table_name="content_posts")
    op.drop_index("ix_content_posts_owner_status", table_name="content_posts")
    op.drop_table("content_posts")

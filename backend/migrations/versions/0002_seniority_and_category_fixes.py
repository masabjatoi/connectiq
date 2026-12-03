"""Phase 2: seniority level and category fixes.

Adds `connections.seniority`, `connections.auto_categories` (what the rules said), `connections.categories_overridden`
and the `category_overrides` table. Existing results are backfilled: `auto_categories` copies `categories`, and
seniority is computed with the current rules, so files processed before this migration get the new filter too.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BATCH = 2000


def upgrade() -> None:
    op.create_table(
        "category_overrides",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("profile_key", sa.Text(), nullable=False),
        sa.Column("categories", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_category_overrides_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_category_overrides")),
        sa.UniqueConstraint("owner_id", "profile_key", name="uq_category_overrides_owner_key"),
    )
    op.add_column("connections", sa.Column("auto_categories", postgresql.ARRAY(sa.Text()), nullable=True))
    op.execute("UPDATE connections SET auto_categories = categories")
    op.alter_column("connections", "auto_categories", nullable=False)
    op.add_column(
        "connections",
        sa.Column("categories_overridden", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("connections", sa.Column("seniority", sa.Text(), server_default="unknown", nullable=False))
    op.create_index(
        "ix_connections_owner_profile_key", "connections", ["owner_id", "profile_key"], unique=False
    )
    _backfill_seniority()


def _backfill_seniority() -> None:
    # Imported here: the rules are plain functions with no database or settings dependency.
    from app.modules.connections.rules import seniority

    bind = op.get_bind()
    last_id = None
    while True:
        query = "SELECT id, position, categories FROM connections WHERE position IS NOT NULL"
        params: dict[str, object] = {"n": BATCH}
        if last_id is not None:
            query += " AND id > :last"
            params["last"] = last_id
        rows = bind.execute(sa.text(query + " ORDER BY id LIMIT :n"), params).all()
        if not rows:
            break
        bind.execute(
            sa.text("UPDATE connections SET seniority = :s WHERE id = :id"),
            [{"id": r.id, "s": seniority(r.position, list(r.categories))} for r in rows],
        )
        last_id = rows[-1].id


def downgrade() -> None:
    op.drop_index("ix_connections_owner_profile_key", table_name="connections")
    op.drop_column("connections", "seniority")
    op.drop_column("connections", "categories_overridden")
    op.drop_column("connections", "auto_categories")
    op.drop_table("category_overrides")

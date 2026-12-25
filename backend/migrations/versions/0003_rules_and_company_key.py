"""Phase 3: the user's own rules and categories, and the company key.

Adds `classification_rules`, `custom_categories`, `users.rules_revision` and `connections.company_key` (backfilled
from `company`). Existing results are not re-classified here: their jobs carry the old ruleset version, so the
app re-classifies them in the background the next time they are opened.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BATCH = 2000


def _timestamps() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "classification_rules",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("match", sa.Text(), nullable=False),
        sa.Column("phrase", sa.Text(), nullable=False),
        sa.Column("phrase_key", sa.Text(), nullable=False),
        sa.Column(
            "add_categories", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column(
            "remove_categories", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("level", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("kind in ('category','seniority')", name=op.f("ck_classification_rules_kind")),
        sa.CheckConstraint("match in ('contains','exact')", name=op.f("ck_classification_rules_match")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_classification_rules_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_classification_rules")),
        sa.UniqueConstraint(
            "owner_id", "kind", "match", "phrase_key", name="uq_classification_rules_owner_phrase"
        ),
    )
    op.create_index(op.f("ix_classification_rules_owner_id"), "classification_rules", ["owner_id"])
    op.create_table(
        "custom_categories",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("label_key", sa.Text(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_custom_categories_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_custom_categories")),
        sa.UniqueConstraint("owner_id", "key", name="uq_custom_categories_owner_key"),
        sa.UniqueConstraint("owner_id", "label_key", name="uq_custom_categories_owner_label"),
    )
    op.create_index(op.f("ix_custom_categories_owner_id"), "custom_categories", ["owner_id"])
    op.add_column("users", sa.Column("rules_revision", sa.Integer(), server_default="0", nullable=False))
    op.add_column("connections", sa.Column("company_key", sa.Text(), nullable=True))
    _backfill_company_key()
    op.create_index("ix_connections_job_company_key", "connections", ["job_id", "company_key"])


def _backfill_company_key() -> None:
    from app.modules.connections.normalize import company_key  # a pure function, no settings or database

    bind = op.get_bind()
    names = (
        bind.execute(sa.text("SELECT DISTINCT company FROM connections WHERE company IS NOT NULL"))
        .scalars()
        .all()
    )
    pairs = [{"c": name, "k": company_key(name)} for name in names]
    for start in range(0, len(pairs), BATCH):
        bind.execute(
            sa.text("UPDATE connections SET company_key = :k WHERE company = :c"),
            pairs[start : start + BATCH],
        )


def downgrade() -> None:
    # Own category keys ("c_" + 10 hex characters) mean nothing without their table: take them out of results.
    # Matched exactly: a looser pattern such as LIKE 'c_%' would also hit the built-in key "c_level".
    own = "'^c_[0-9a-f]{10}$'"
    for table, column in (
        ("connections", "categories"),
        ("connections", "auto_categories"),
        ("category_overrides", "categories"),
    ):
        op.execute(
            f"UPDATE {table} SET {column} = ARRAY(SELECT k FROM unnest({column}) AS k WHERE k !~ {own})"
            f" WHERE EXISTS (SELECT 1 FROM unnest({column}) AS k WHERE k ~ {own})"
        )
    op.execute("DELETE FROM category_overrides WHERE cardinality(categories) = 0")
    op.execute(
        "UPDATE connections SET categories = auto_categories, categories_overridden = false"
        " WHERE cardinality(categories) = 0"
    )
    op.execute("UPDATE connections SET categories = ARRAY['other'] WHERE cardinality(categories) = 0")
    op.execute(
        "UPDATE connections SET auto_categories = ARRAY['other'] WHERE cardinality(auto_categories) = 0"
    )
    op.drop_index("ix_connections_job_company_key", table_name="connections")
    op.drop_column("connections", "company_key")
    op.drop_column("users", "rules_revision")
    op.drop_index(op.f("ix_custom_categories_owner_id"), table_name="custom_categories")
    op.drop_table("custom_categories")
    op.drop_index(op.f("ix_classification_rules_owner_id"), table_name="classification_rules")
    op.drop_table("classification_rules")

"""LinkedIn workspace: the official-API connection, the publishing queue, live events and paired extensions.

Five new tables. No existing table or row changes, so downgrading only removes what this added.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PUBLICATION = "'scheduled', 'publishing', 'published', 'failed', 'needs_check', 'cancelled'"


def _at(name: str, *, now: bool = False, nullable: bool = True) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable and not now,
        server_default=sa.func.now() if now else None,
    )


def _owner() -> sa.Column[object]:
    return sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "app_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        _owner(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        _at("created_at", now=True),
    )
    op.create_index("ix_app_events_owner_id_seq", "app_events", ["owner_id", "id"])

    op.create_table(
        "linkedin_accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _owner(),
        sa.Column("member_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text()),
        sa.Column("email", sa.Text()),
        sa.Column("picture_url", sa.Text()),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("access_token_enc", sa.Text(), nullable=False),
        sa.Column("refresh_token_enc", sa.Text()),
        _at("expires_at"),
        _at("refresh_expires_at"),
        sa.Column("status", sa.Text(), nullable=False),
        _at("connected_at", now=True),
        _at("last_checked_at"),
        sa.Column("last_error", sa.Text()),
        _at("created_at", now=True),
        _at("updated_at", now=True),
        sa.UniqueConstraint("owner_id", name="uq_linkedin_accounts_owner_id"),
        sa.CheckConstraint(
            "status in ('connected', 'expired', 'revoked', 'error')", name=op.f("ck_linkedin_accounts_status")
        ),
    )

    op.create_table(
        "linkedin_publications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _owner(),
        sa.Column(
            "post_id", sa.Uuid(), sa.ForeignKey("content_posts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("linkedin_accounts.id", ondelete="SET NULL")),
        sa.Column("status", sa.Text(), nullable=False),
        _at("scheduled_for", nullable=False),
        _at("next_attempt_at", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("commentary", sa.Text(), nullable=False),
        sa.Column("visibility", sa.Text(), nullable=False),
        _at("started_at"),
        _at("published_at"),
        sa.Column("linkedin_urn", sa.Text()),
        sa.Column("published_url", sa.Text()),
        sa.Column("error_code", sa.Text()),
        sa.Column("error_message", sa.Text()),
        sa.Column("http_status", sa.Integer()),
        _at("created_at", now=True),
        _at("updated_at", now=True),
        sa.CheckConstraint(f"status in ({PUBLICATION})", name=op.f("ck_linkedin_publications_status")),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_linkedin_publications_attempts")),
    )
    op.create_index("ix_linkedin_publications_post_id", "linkedin_publications", ["post_id"])
    op.create_index("ix_linkedin_publications_account_id", "linkedin_publications", ["account_id"])
    op.create_index("ix_linkedin_publications_due", "linkedin_publications", ["status", "next_attempt_at"])
    op.create_index("ix_linkedin_publications_owner", "linkedin_publications", ["owner_id", "created_at"])
    # The database itself refuses a second live publication of the same post.
    op.create_index(
        "uq_linkedin_publications_one_active",
        "linkedin_publications",
        ["post_id"],
        unique=True,
        postgresql_where=sa.text("status in ('scheduled', 'publishing', 'needs_check')"),
    )
    op.create_index(
        "uq_linkedin_publications_urn",
        "linkedin_publications",
        ["linkedin_urn"],
        unique=True,
        postgresql_where=sa.text("linkedin_urn IS NOT NULL"),
    )

    op.create_table(
        "linkedin_publication_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _owner(),
        sa.Column(
            "publication_id",
            sa.Uuid(),
            sa.ForeignKey("linkedin_publications.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_status", sa.Text()),
        sa.Column("to_status", sa.Text(), nullable=False),
        sa.Column("note", sa.Text()),
        _at("created_at", now=True),
    )
    op.create_index("ix_linkedin_publication_events_owner_id", "linkedin_publication_events", ["owner_id"])
    op.create_index(
        "ix_linkedin_publication_events_publication_id", "linkedin_publication_events", ["publication_id"]
    )

    op.create_table(
        "extension_installations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version", sa.Text()),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("user_code_hash", sa.Text(), nullable=False),
        sa.Column("code_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text()),
        _at("created_at", now=True),
        _at("pairing_expires_at", nullable=False),
        _at("approved_at"),
        _at("last_seen_at"),
        _at("expires_at"),
        _at("revoked_at"),
        sa.CheckConstraint(
            "status in ('pending', 'approved', 'active', 'revoked')",
            name=op.f("ck_extension_installations_status"),
        ),
        sa.CheckConstraint(
            "status in ('pending', 'revoked') or owner_id is not null",
            name=op.f("ck_extension_installations_owner"),
        ),
    )
    op.create_index("ix_extension_installations_owner_id", "extension_installations", ["owner_id"])
    op.create_index(
        "uq_extension_installations_token_hash",
        "extension_installations",
        ["token_hash"],
        unique=True,
        postgresql_where=sa.text("token_hash is not null"),
    )


def downgrade() -> None:
    for table in (
        "extension_installations",
        "linkedin_publication_events",
        "linkedin_publications",
        "linkedin_accounts",
        "app_events",
    ):
        op.drop_table(table)

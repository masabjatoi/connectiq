"""Account basics: a proven email address, one-time email links, account deletion and the first-time setup.

- users gains email_verified_at (when the address was proven), deletion_requested_at (the account is closed and
  the worker is deleting it) and setup_finished_at (the first-time setup was finished or skipped).
- account_tokens: one-time links sent by email. Only the SHA-256 of a link's token is stored.
- Indexes on three links that deleting an account follows once per row: without them, a full account took 30 s.

Accounts that already have people don't need the setup guide, so it counts as finished for them. No address is
marked as verified: nobody has proven one yet.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = ("email_verified_at", "deletion_requested_at", "setup_finished_at")
INDEXES = (
    ("ix_contact_facts_evidence_id", "contact_facts", "evidence_id"),
    ("ix_company_facts_evidence_id", "company_facts", "evidence_id"),
    ("ix_contacts_latest_connection_id", "contacts", "latest_connection_id"),
)


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column("users", sa.Column(name, sa.DateTime(timezone=True)))
    op.execute(
        "UPDATE users u SET setup_finished_at = now()"
        " WHERE EXISTS (SELECT 1 FROM contacts c WHERE c.owner_id = u.id)"
    )
    op.create_table(
        "account_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "purpose in ('verify_email', 'reset_password')", name=op.f("ck_account_tokens_purpose")
        ),
        sa.UniqueConstraint("token_hash", name=op.f("uq_account_tokens_token_hash")),
    )
    op.create_index(op.f("ix_account_tokens_user_id"), "account_tokens", ["user_id"])
    for name, table, column in INDEXES:
        op.create_index(op.f(name), table, [column])


def downgrade() -> None:
    for name, table, _ in INDEXES:
        op.drop_index(op.f(name), table_name=table)
    op.drop_table("account_tokens")
    for name in reversed(COLUMNS):
        op.drop_column("users", name)

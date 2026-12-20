"""Phase 7: LinkedIn archive import.

Adds archive imports (previewed, then applied or discarded; raw files kept only until then), conversations,
their participants (linked to contacts by exact profile URL only), messages and invitations (each with a
fingerprint unique per owner, so re-importing never duplicates), the match review queue, a link from import
batches to the archive they came from, and a relationship summary on contacts (messages sent and received,
first and last message, last reply). No existing data changes; the new contact columns start at 0 / empty.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


def _owner(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["owner_id"], ["users.id"], name=op.f(f"fk_{table}_owner_id_users"), ondelete="CASCADE"
    )


def _timestamps() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "archive_imports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="previewed", nullable=False),
        sa.Column("owner_profile_key", sa.Text(), nullable=True),
        sa.Column("members", postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("preview", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("result", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("connections_upload_id", sa.Uuid(), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            _in("status", ("previewed", "applied", "discarded")), name=op.f("ck_archive_imports_status")
        ),
        _owner("archive_imports"),
        sa.ForeignKeyConstraint(
            ["connections_upload_id"],
            ["uploads.id"],
            name=op.f("fk_archive_imports_connections_upload_id_uploads"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_archive_imports")),
        sa.UniqueConstraint("owner_id", "sha256", name="uq_archive_imports_owner_sha256"),
    )
    op.create_index(op.f("ix_archive_imports_owner_id"), "archive_imports", ["owner_id"])

    op.create_table(
        "archive_files",
        sa.Column("archive_import_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["archive_import_id"],
            ["archive_imports.id"],
            name=op.f("fk_archive_files_archive_import_id_archive_imports"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("archive_import_id", "name", name=op.f("pk_archive_files")),
    )

    op.add_column("import_batches", sa.Column("archive_import_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_import_batches_archive_import_id_archive_imports"),
        "import_batches",
        "archive_imports",
        ["archive_import_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_import_batches_archive_import_id"), "import_batches", ["archive_import_id"])

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("folder", sa.Text(), nullable=True),
        sa.Column("first_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("message_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        _owner("conversations"),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["import_batches.id"],
            name=op.f("fk_conversations_batch_id_import_batches"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint("owner_id", "external_id", name="uq_conversations_owner_external_id"),
    )
    op.create_index(op.f("ix_conversations_owner_id"), "conversations", ["owner_id"])
    op.create_index(
        "ix_conversations_owner_last_message_at", "conversations", ["owner_id", "last_message_at"]
    )

    op.create_table(
        "conversation_participants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("profile_key", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("placeholder", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("match_method", sa.Text(), nullable=True),
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            _in("match_method", ("profile_url", "manual")),
            name=op.f("ck_conversation_participants_match_method"),
        ),
        sa.CheckConstraint(
            "profile_key IS NOT NULL OR name IS NOT NULL OR placeholder",
            name=op.f("ck_conversation_participants_identified"),
        ),
        _owner("conversation_participants"),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_conversation_participants_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_conversation_participants_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_participants")),
    )
    for col in ("owner_id", "conversation_id", "profile_key", "contact_id"):
        op.create_index(op.f(f"ix_conversation_participants_{col}"), "conversation_participants", [col])
    op.create_index(
        "uq_conversation_participants_key",
        "conversation_participants",
        ["conversation_id", "profile_key"],
        unique=True,
        postgresql_where=sa.text("profile_key IS NOT NULL"),
    )
    op.create_index(
        "uq_conversation_participants_name",
        "conversation_participants",
        ["conversation_id", "name"],
        unique=True,
        postgresql_where=sa.text("profile_key IS NULL"),
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("sender_name", sa.Text(), nullable=True),
        sa.Column("sender_profile_key", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("folder", sa.Text(), nullable=True),
        sa.Column("has_attachments", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("direction in ('outbound', 'inbound')", name=op.f("ck_messages_direction")),
        _owner("messages"),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_messages_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["import_batches.id"],
            name=op.f("fk_messages_batch_id_import_batches"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint("owner_id", "source_ref", name="uq_messages_owner_source_ref"),
    )
    op.create_index(op.f("ix_messages_owner_id"), "messages", ["owner_id"])
    op.create_index("ix_messages_conversation_sent_at", "messages", ["conversation_id", "sent_at"])

    op.create_table(
        "invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("counterpart_name", sa.Text(), nullable=True),
        sa.Column("counterpart_profile_key", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("direction in ('outgoing', 'incoming')", name=op.f("ck_invitations_direction")),
        _owner("invitations"),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_invitations_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["import_batches.id"],
            name=op.f("fk_invitations_batch_id_import_batches"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitations")),
        sa.UniqueConstraint("owner_id", "source_ref", name="uq_invitations_owner_source_ref"),
    )
    for col in ("owner_id", "counterpart_profile_key", "contact_id"):
        op.create_index(op.f(f"ix_invitations_{col}"), "invitations", [col])

    op.create_table(
        "match_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("archive_import_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.Text(), server_default="participant", nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=True),
        sa.Column("profile_key", sa.Text(), nullable=True),
        sa.Column("candidates", postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("status", sa.Text(), server_default="open", nullable=False),
        sa.Column("resolved_contact_id", sa.Uuid(), nullable=True),
        sa.Column("resolved_by", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(_in("kind", ("participant",)), name=op.f("ck_match_reviews_kind")),
        sa.CheckConstraint(
            _in("reason", ("not_a_connection", "no_profile_url")), name=op.f("ck_match_reviews_reason")
        ),
        sa.CheckConstraint(
            _in("status", ("open", "linked", "created", "dismissed")), name=op.f("ck_match_reviews_status")
        ),
        _owner("match_reviews"),
        sa.ForeignKeyConstraint(
            ["archive_import_id"],
            ["archive_imports.id"],
            name=op.f("fk_match_reviews_archive_import_id_archive_imports"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"],
            ["conversation_participants.id"],
            name=op.f("fk_match_reviews_subject_id_conversation_participants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_contact_id"],
            ["contacts.id"],
            name=op.f("fk_match_reviews_resolved_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_match_reviews")),
        sa.UniqueConstraint("owner_id", "kind", "subject_id", name="uq_match_reviews_subject"),
    )
    op.create_index("ix_match_reviews_owner_status", "match_reviews", ["owner_id", "status"])

    op.add_column("contacts", sa.Column("messages_sent", sa.Integer(), server_default="0", nullable=False))
    op.add_column(
        "contacts", sa.Column("messages_received", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("contacts", sa.Column("first_message_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("contacts", sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("contacts", sa.Column("last_reply_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_contacts_owner_last_message_at", "contacts", ["owner_id", "last_message_at"])

    # Phase 6 limited batch kinds to the archive files; nothing to widen. Messages batches need no job.


def downgrade() -> None:
    op.drop_index("ix_contacts_owner_last_message_at", table_name="contacts")
    for col in ("last_reply_at", "last_message_at", "first_message_at", "messages_received", "messages_sent"):
        op.drop_column("contacts", col)
    op.drop_table("match_reviews")
    op.drop_table("invitations")
    op.drop_table("messages")
    op.drop_table("conversation_participants")
    op.drop_table("conversations")
    op.drop_index(op.f("ix_import_batches_archive_import_id"), table_name="import_batches")
    op.drop_constraint(
        op.f("fk_import_batches_archive_import_id_archive_imports"), "import_batches", type_="foreignkey"
    )
    op.drop_column("import_batches", "archive_import_id")
    op.drop_table("archive_files")
    op.drop_table("archive_imports")

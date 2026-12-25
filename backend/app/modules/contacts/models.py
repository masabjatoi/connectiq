"""The canonical CRM records: one contact per person, one company per company, and where each value came from.

- `connections` (per import) stay the original imported rows and are never edited.
- `contacts` is the one permanent record per person (owner + normalized profile URL). Other features point at it.
- `contact_facts` holds every value asserted about a contact field by someone or something other than the import
  (you, research, rules, a model), with source, status, confidence, evidence and time. `resolve.py` decides which
  value the contact shows, and never lets an inferred value beat an imported or manual one.
- `import_batches` records each import; its history stays when the uploaded file is deleted.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

# Fields that carry provenance in Phase 6.
FIELDS = ("position", "company", "email", "country", "city")
# Values an import (the LinkedIn connections export) provides for a field.
IMPORTED_FIELDS = ("position", "company", "email")

# Fact statuses, strongest first. A field's state is one of these, or "unknown" / "conflicting".
FACT_STATUSES = ("manually_verified", "verified", "unverified", "inferred", "unknown")
FIELD_STATES = ("manually_verified", "verified", "unverified", "inferred", "unknown", "conflicting")
SOURCES = ("import", "user_file", "manual", "inference", "research", "llm", "provider", "archive")
# Sources that may only ever produce guesses.
GUESS_SOURCES = frozenset({"inference", "llm"})
# Sources that are you.
MANUAL_SOURCES = frozenset({"manual"})
BATCH_KINDS = (
    "connections",
    "messages",
    "invitations",
    "saved_items",
    "job_applications",
    "saved_jobs",
    "company_follows",
)
EVIDENCE_KINDS = ("url", "note", "import_row", "message", "llm_output")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


class Company(IdMixin, TimestampMixin, Base):
    """One company per owner and normalized name (`company_key`), shared by all its contacts."""

    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("owner_id", "company_key", name="uq_companies_owner_key"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company_key: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)  # the most common spelling
    # Company intelligence (filled by later phases, each with its own provenance). Headquarters is the company's,
    # never a person's location.
    website: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(Text)
    hq_country: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)
    size_band: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    careers_url: Mapped[str | None] = mapped_column(Text)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Per researched field: manually_verified, verified, unverified, inferred, unknown or conflicting (company_facts).
    field_status: Mapped[dict[str, str]] = mapped_column(JSONB, server_default=text("'{}'"))
    researched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportBatch(IdMixin, Base):
    """One import. Kept, with its counts, after the uploaded file is deleted."""

    __tablename__ = "import_batches"
    __table_args__ = (
        CheckConstraint(_in("kind", BATCH_KINDS), name="kind"),
        CheckConstraint("status in ('applied', 'removed')", name="status"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text, default="connections", server_default="connections")
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("processing_jobs.id", ondelete="SET NULL"), unique=True
    )
    source_filename: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default="applied", server_default="applied")
    rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    contacts_new: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    contacts_existing: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rows_unlinked: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Contacts whose imported position / company / email differs from their previous import.
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Messages and invitations batches come from a LinkedIn archive import (Phase 7).
    archive_import_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("archive_imports.id", ondelete="SET NULL"), index=True
    )


class Contact(IdMixin, TimestampMixin, Base):
    """The one CRM record of a person. Values here are resolved; their provenance is in `contact_facts`."""

    __tablename__ = "contacts"
    __table_args__ = (
        Index(
            "uq_contacts_owner_profile_key",
            "owner_id",
            "profile_key",
            unique=True,
            postgresql_where=text("profile_key IS NOT NULL"),
        ),
        Index("ix_contacts_owner_company", "owner_id", "company_id"),
        Index(
            "ix_contacts_search",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    profile_key: Mapped[str | None] = mapped_column(Text)
    profile_url: Mapped[str | None] = mapped_column(Text)
    first_name: Mapped[str | None] = mapped_column(Text)
    last_name: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(Text)
    # Resolved values (see resolve.py). Person location (country, city) is never taken from the company.
    position: Mapped[str | None] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(Text)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    email: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    # The state of each field: {"country": "unknown", "position": "unverified", ...}
    field_status: Mapped[dict[str, str]] = mapped_column(JSONB, server_default=text("'{}'"))
    connected_on: Mapped[date | None] = mapped_column(Date)
    # The newest import row of this person: categories and seniority are read from it.
    latest_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "connections.id", ondelete="SET NULL", use_alter=True, name="fk_contacts_latest_connection"
        ),
        index=True,
    )
    first_seen_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL")
    )
    last_seen_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL")
    )
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Relationship summary from imported messages (Phase 7), kept in step by archive.relationship.refresh.
    messages_sent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    messages_received: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    first_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the public LinkedIn profile was last looked up (profile lookup), found or not.
    profile_looked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("ix_contacts_owner_country", Contact.owner_id, func.lower(Contact.country))
Index("ix_contacts_owner_last_message_at", Contact.owner_id, Contact.last_message_at)


class Evidence(IdMixin, Base):
    """Something a fact rests on: a page, a note, an import row, a message, a model's output."""

    __tablename__ = "evidence"
    __table_args__ = (CheckConstraint(_in("kind", EVIDENCE_KINDS), name="kind"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    excerpt: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContactFact(IdMixin, Base):
    """One value asserted about one field of a contact. Never edited: a newer fact supersedes it."""

    __tablename__ = "contact_facts"
    __table_args__ = (
        CheckConstraint(_in("field", FIELDS), name="field"),
        CheckConstraint(_in("status", FACT_STATUSES), name="status"),
        CheckConstraint(_in("source", SOURCES), name="source"),
        CheckConstraint("confidence is null or (confidence >= 0 and confidence <= 1)", name="confidence"),
        # A guess stays a guess: rules and models can only produce inferred facts.
        CheckConstraint(
            "source not in ('inference', 'llm') or status = 'inferred'", name="guess_is_inferred"
        ),
        CheckConstraint("status = 'unknown' or value is not null", name="value"),
        Index(
            "ix_contact_facts_current",
            "contact_id",
            "field",
            postgresql_where=text("superseded_at IS NULL"),
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"))
    field: Mapped[str] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence.id", ondelete="SET NULL"), index=True
    )
    note: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text, default="user", server_default="user")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

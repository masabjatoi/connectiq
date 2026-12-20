import uuid
from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class Connection(IdMixin, Base):
    """One valid row of a processed file."""

    __tablename__ = "connections"
    __table_args__ = (
        Index(
            "uq_connections_job_profile_key",
            "job_id",
            "profile_key",
            unique=True,
            postgresql_where=text("profile_key IS NOT NULL"),
        ),
        Index("ix_connections_job_row", "job_id", "row_number"),
        # Applying a saved category fix finds the person in every job of the owner.
        Index("ix_connections_owner_profile_key", "owner_id", "profile_key"),
        Index("ix_connections_categories", "categories", postgresql_using="gin"),
        Index("ix_connections_job_company_key", "job_id", "company_key"),
        Index(
            "ix_connections_search",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    row_number: Mapped[int] = mapped_column(Integer)
    first_name: Mapped[str | None] = mapped_column(Text)
    last_name: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(Text)
    profile_url: Mapped[str | None] = mapped_column(Text)
    profile_key: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    # The company name without case, punctuation or legal suffix (normalize.company_key): grouping and exact match.
    company_key: Mapped[str | None] = mapped_column(Text)
    position: Mapped[str | None] = mapped_column(Text)
    connected_on: Mapped[date | None] = mapped_column(Date)
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # What the rules said. `categories` differs only when the user fixed it (`categories_overridden`).
    auto_categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    categories_overridden: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    seniority: Mapped[str] = mapped_column(Text, server_default="unknown")
    # Lower-cased name, company and position: the target of the trigram search index.
    search_text: Mapped[str] = mapped_column(Text)
    # The canonical contact this row belongs to (set when the import finishes; NULL for rows without a profile URL).
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL"), index=True
    )


class CategoryOverride(IdMixin, TimestampMixin, Base):
    """A user's fix of one person's categories, keyed by the normalized profile URL.

    Applied to that person in every job of the user, including files processed later.
    """

    __tablename__ = "category_overrides"
    __table_args__ = (UniqueConstraint("owner_id", "profile_key", name="uq_category_overrides_owner_key"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    profile_key: Mapped[str] = mapped_column(Text)
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))


class RowIssue(IdMixin, Base):
    """A skipped or flagged row. Codes and field names only; never the cell's value."""

    __tablename__ = "row_issues"
    __table_args__ = (Index("ix_row_issues_job_row", "job_id", "row_number"),)

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    row_number: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(Text)  # skipped | duplicate | warning
    code: Mapped[str] = mapped_column(Text)
    field: Mapped[str | None] = mapped_column(Text)
    duplicate_of_row: Mapped[int | None] = mapped_column(Integer)

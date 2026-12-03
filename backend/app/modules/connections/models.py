import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin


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
        Index("ix_connections_categories", "categories", postgresql_using="gin"),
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
    position: Mapped[str | None] = mapped_column(Text)
    connected_on: Mapped[date | None] = mapped_column(Date)
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # Lower-cased name, company and position: the target of the trigram search index.
    search_text: Mapped[str] = mapped_column(Text)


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

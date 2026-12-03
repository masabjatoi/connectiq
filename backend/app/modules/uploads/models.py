import uuid
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Integer, LargeBinary, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class Upload(IdMixin, TimestampMixin, Base):
    """A validated CSV. Metadata only; the bytes live in `upload_contents` until processing completes."""

    __tablename__ = "uploads"
    __table_args__ = (UniqueConstraint("owner_id", "sha256", name="uq_uploads_owner_sha256"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(Text)  # display text only, never used as a path
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(Text)
    encoding: Mapped[str] = mapped_column(Text)
    delimiter: Mapped[str] = mapped_column(Text)
    header_row: Mapped[int] = mapped_column(Integer)
    columns: Mapped[list[str]] = mapped_column(JSONB)
    column_map: Mapped[dict[str, Any]] = mapped_column(JSONB)
    unknown_columns: Mapped[list[str]] = mapped_column(JSONB)
    warnings: Mapped[list[str]] = mapped_column(JSONB)
    data_rows: Mapped[int] = mapped_column(Integer)


class UploadContent(Base):
    """The temporary copy of the file, deleted once its job has completed."""

    __tablename__ = "upload_contents"

    upload_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("uploads.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[bytes] = mapped_column(LargeBinary)

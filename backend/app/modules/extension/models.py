"""Browser extensions paired with your account.

Pairing works like signing in on a TV: the extension asks for a pairing and gets a one-time secret and a short
code; you, signed in to ConnectIQ, type that code to approve it; the extension then exchanges its secret for a
token, once. Only hashes of the secret and the token are stored, and you can revoke an extension at any time.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin

STATUSES = ("pending", "approved", "active", "revoked")


class ExtensionInstallation(IdMixin, Base):
    __tablename__ = "extension_installations"
    __table_args__ = (
        CheckConstraint(f"status in ({', '.join(repr(s) for s in STATUSES)})", name="status"),
        CheckConstraint("status in ('pending', 'revoked') or owner_id is not null", name="owner"),
        Index(
            "uq_extension_installations_token_hash",
            "token_hash",
            unique=True,
            postgresql_where=text("token_hash is not null"),
        ),
    )

    # Empty until someone signed in approves the pairing.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    user_code_hash: Mapped[str] = mapped_column(Text)
    code_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    secret_hash: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    pairing_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

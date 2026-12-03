import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class CustomCategory(IdMixin, TimestampMixin, Base):
    """A category the user created. Usable everywhere a built-in category is."""

    __tablename__ = "custom_categories"
    __table_args__ = (
        UniqueConstraint("owner_id", "key", name="uq_custom_categories_owner_key"),
        UniqueConstraint("owner_id", "label_key", name="uq_custom_categories_owner_label"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(Text)  # "c_" + 10 hex characters; never changes
    label: Mapped[str] = mapped_column(Text)
    label_key: Mapped[str] = mapped_column(Text)  # lower-cased, single-spaced label: no two alike per user


class ClassificationRule(IdMixin, TimestampMixin, Base):
    """One of the user's own rules. See connections/ruleset.py for how rules apply."""

    __tablename__ = "classification_rules"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "kind", "match", "phrase_key", name="uq_classification_rules_owner_phrase"
        ),
        CheckConstraint("kind in ('category','seniority')", name="kind"),
        CheckConstraint("match in ('contains','exact')", name="match"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    match: Mapped[str] = mapped_column(Text)
    phrase: Mapped[str] = mapped_column(Text)  # as the user typed it, for display
    phrase_key: Mapped[str] = mapped_column(Text)  # normalized: what is matched
    add_categories: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    remove_categories: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    level: Mapped[str | None] = mapped_column(Text)

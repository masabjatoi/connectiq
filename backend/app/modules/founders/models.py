"""Founder intelligence: who founded what, what is known about it and how sure that is, and where you could be useful.

- `founders`: one record per person. A connection's name, title, company and place are always read live from its
  contact; the record only adds what the contact doesn't hold. A founder found outside the network has no contact
  (`origin = 'discovery'`) and never appears among your connections.
- `founder_findings`: one statement each. A `fact` names the page it came from; an `inference` says it is one.
  Findings are replaced, never edited: `superseded_at` keeps the old ones.
- `founder_ideas`: up to three ways you could be useful, always hypotheses, each naming the findings it rests on.
- `founder_settings`: what you can offer, the time you have, and companies to leave out.

The collaboration pipeline here is separate from job opportunities (`opportunities`). Messages stay in outreach.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

Pairs = tuple[tuple[str, str], ...]

STATUSES: Pairs = (
    ("confirmed", "Confirmed founder"),  # a public source says so, not only their own title
    ("claimed", "Says founder, not checked"),
    ("potential", "Possible founder"),
    ("not_founder", "Not a founder"),
)
ROLES: Pairs = (
    ("founder", "Founder"),
    ("co_founder", "Co-founder"),
    ("technical_founder", "Technical founder"),
    ("owner", "Owner"),
    ("chief_executive", "Chief executive"),
    ("managing_director", "Managing director"),
    ("entrepreneur", "Entrepreneur"),
    ("other", "Other"),
)
RESEARCH_STATUSES: Pairs = (
    ("none", "Not researched"),
    ("queued", "Waiting for research"),
    ("done", "Researched"),
    ("insufficient", "Not enough evidence"),
)
PIPELINE: Pairs = (
    ("discovered", "Discovered"),
    ("researching", "Researching"),
    ("research_completed", "Research completed"),
    ("opportunity_identified", "Opportunity identified"),
    ("contribution_prepared", "Contribution prepared"),
    ("ready_for_engagement", "Ready for engagement"),
    ("relationship_started", "Relationship started"),
    ("discussion_ongoing", "Discussion ongoing"),
    ("collaboration_proposed", "Collaboration proposed"),
    ("collaboration_active", "Collaboration active"),
    ("nurture", "Nurture"),
    ("closed", "Closed"),
)
COMPANY_STAGES: Pairs = (
    ("idea", "Idea or pre-launch"),
    ("early", "Early stage"),
    ("growing", "Growing"),
    ("established", "Established"),
)
VENTURE_TYPES: Pairs = (
    ("startup", "Startup"),  # builds its own product
    ("agency", "Agency or services firm"),
    ("small_business", "Small business"),
    ("solo", "Freelancer or personal brand"),
    ("community", "Community or non-profit"),
    ("established", "Established company"),
)
BUSINESS_MODELS: Pairs = (
    ("saas", "Software (SaaS)"),
    ("services", "Services or agency"),
    ("marketplace", "Marketplace"),
    ("ecommerce", "E-commerce"),
    ("consumer", "Consumer product"),
    ("community", "Community or non-profit"),
    ("other", "Other"),
)
TOPICS: Pairs = (
    ("company", "What the company does"),
    ("product", "Product or service"),
    ("customers", "Customers"),
    ("problem", "Problem it solves"),
    ("difference", "What makes it different"),
    ("business_model", "Business model"),
    ("technology", "Technology"),
    ("stage", "Company stage"),
    ("momentum", "Launches, hiring and growth"),
    ("priorities", "Current priorities"),
    ("challenge", "Challenges and openings"),
    ("headquarters", "Headquarters"),
    ("market", "Where it operates"),
    ("background", "Founder's background"),
    ("ventures", "Previous ventures"),
    ("interests", "What the founder cares about"),
    ("public_work", "Public posts, talks and interviews"),
)
SOURCE_TYPES: Pairs = (
    ("website", "Company website"),
    ("product_page", "Product page"),
    ("linkedin", "Public LinkedIn page"),
    ("interview", "Interview or podcast"),
    ("news", "News or press"),
    ("case_study", "Case study"),
    ("blog", "Blog"),
    ("github", "GitHub"),
    ("docs", "Documentation"),
    ("job_post", "Job post"),
    ("directory", "Company directory"),
    ("own_knowledge", "You know this yourself"),
    ("other", "Other"),
)
IDEA_KINDS: Pairs = (
    ("technical", "Technical contribution"),
    ("product", "Product collaboration"),
    ("strategic", "Strategic collaboration"),
)
IDEA_STATUSES: Pairs = (
    ("idea", "Idea"),
    ("preparing", "Preparing"),
    ("ready", "Ready to show"),
    ("shared", "Shared"),
    ("dropped", "Dropped"),
)
STRATEGIES: Pairs = (
    ("product_insight", "Show a small product improvement"),
    ("business_observation", "Share a business observation"),
    ("technical_teardown", "Prepare a technical teardown"),
    ("build_together", "Build something small together"),
    ("public_first", "Contribute in public first"),
    ("shared_ground", "Start from work you have in common"),
    ("small_experiment", "Offer a small experiment"),
    ("introduction", "Ask for an introduction"),
    ("wait", "Not yet"),
)
CONFIDENCE = ("high", "medium", "low")
DIFFICULTIES = ("low", "medium", "high")
# Stages research may move someone through by itself; everything later is your decision.
AUTOMATIC_STAGES = ("discovered", "researching", "research_completed", "opportunity_identified")


def keys(pairs: Pairs) -> tuple[str, ...]:
    return tuple(k for k, _ in pairs)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in ({', '.join(repr(v) for v in values)})"


def _opt(column: str, pairs: Pairs) -> str:
    return f"{column} is null or {_in(column, keys(pairs))}"


class Founder(IdMixin, TimestampMixin, Base):
    __tablename__ = "founders"
    __table_args__ = (
        CheckConstraint("origin in ('connection', 'discovery')", name="origin"),
        CheckConstraint(_in("status", keys(STATUSES)), name="status"),
        CheckConstraint("status_source in ('title', 'research', 'user')", name="status_source"),
        CheckConstraint(_in("role", keys(ROLES)), name="role"),
        CheckConstraint(_in("research_status", keys(RESEARCH_STATUSES)), name="research_status"),
        CheckConstraint(_in("stage", keys(PIPELINE)), name="stage"),
        CheckConstraint(_opt("company_stage", COMPANY_STAGES), name="company_stage"),
        CheckConstraint(_opt("venture_type", VENTURE_TYPES), name="venture_type"),
        CheckConstraint(_opt("business_model", BUSINESS_MODELS), name="business_model"),
        CheckConstraint("tier is null or tier between 1 and 4", name="tier"),
        CheckConstraint("contact_id is not null or name is not null", name="has_name"),
        CheckConstraint(
            "off_limits_source is null or off_limits_source in ('list', 'user')", name="off_limits_source"
        ),
        Index(
            "uq_founders_owner_contact",
            "owner_id",
            "contact_id",
            unique=True,
            postgresql_where=text("contact_id IS NOT NULL"),
        ),
        Index(
            "uq_founders_owner_profile_key",
            "owner_id",
            "profile_key",
            unique=True,
            postgresql_where=text("profile_key IS NOT NULL"),
        ),
        Index("ix_founders_owner_stage", "owner_id", "stage"),
        Index("ix_founders_owner_score", "owner_id", "score"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    origin: Mapped[str] = mapped_column(Text)
    profile_key: Mapped[str | None] = mapped_column(Text)
    # Shown only when there is no contact to read them from.
    name: Mapped[str | None] = mapped_column(Text)
    headline: Mapped[str | None] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(Text)
    profile_url: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)

    status: Mapped[str] = mapped_column(Text)
    status_source: Mapped[str] = mapped_column(Text, default="title", server_default="title")
    status_reason: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, default="founder", server_default="founder")

    # About the company, from research. Used instead of the company record's own guess when set.
    website: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)
    venture_type: Mapped[str | None] = mapped_column(Text)
    company_stage: Mapped[str | None] = mapped_column(Text)
    business_model: Mapped[str | None] = mapped_column(Text)

    research_status: Mapped[str] = mapped_column(Text, default="none", server_default="none")
    researched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage: Mapped[str] = mapped_column(Text, default="discovered", server_default="discovered")
    stage_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why this person is left out of plans and drafts (a company on your list, or your own reason).
    off_limits_reason: Mapped[str | None] = mapped_column(Text)
    off_limits_source: Mapped[str | None] = mapped_column(Text)  # list | user
    next_action: Mapped[str | None] = mapped_column(Text)
    next_action_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    # How to approach them (schemas.Plan). Text to review: nothing is sent from here.
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))

    # Recomputed whenever something they rest on changes (scoring.py).
    score: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    opportunity_score: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    relationship_score: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    tier: Mapped[int | None] = mapped_column(SmallInteger)
    score_detail: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))


class Finding(IdMixin, Base):
    """One thing learned about a founder or their company."""

    __tablename__ = "founder_findings"
    __table_args__ = (
        CheckConstraint(_in("topic", keys(TOPICS)), name="topic"),
        CheckConstraint("kind in ('fact', 'inference')", name="kind"),
        CheckConstraint(_in("confidence", CONFIDENCE), name="confidence"),
        CheckConstraint(_opt("source_type", SOURCE_TYPES), name="source_type"),
        CheckConstraint("actor in ('user', 'agent', 'assistant')", name="actor"),
        # A fact always says where it comes from.
        CheckConstraint(
            "kind = 'inference' or source_url is not null or source_type = 'own_knowledge'",
            name="fact_has_source",
        ),
        Index(
            "ix_founder_findings_current",
            "founder_id",
            "topic",
            postgresql_where=text("superseded_at IS NULL"),
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    founder_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("founders.id", ondelete="CASCADE"))
    topic: Mapped[str] = mapped_column(Text)
    statement: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str | None] = mapped_column(Text)
    excerpt: Mapped[str | None] = mapped_column(Text)
    # When the thing itself happened or was published, if the source says (a launch, a post).
    happened_on: Mapped[date | None] = mapped_column(Date)
    accessed_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    actor: Mapped[str] = mapped_column(Text, default="user", server_default="user")
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Idea(IdMixin, TimestampMixin, Base):
    """A way you could be useful to them. Always a hypothesis."""

    __tablename__ = "founder_ideas"
    __table_args__ = (
        CheckConstraint(_in("kind", keys(IDEA_KINDS)), name="kind"),
        CheckConstraint(_in("status", keys(IDEA_STATUSES)), name="status"),
        CheckConstraint(_in("difficulty", DIFFICULTIES), name="difficulty"),
        CheckConstraint("value_fit between 1 and 3 and skill_fit between 1 and 3", name="fit"),
        CheckConstraint("effort_hours is null or effort_hours between 1 and 200", name="effort_hours"),
        CheckConstraint("actor in ('user', 'agent', 'assistant')", name="actor"),
        Index("ix_founder_ideas_founder", "founder_id"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    founder_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("founders.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    what: Mapped[str] = mapped_column(Text)
    why_it_matters: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(Text)
    finding_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    skills: Mapped[str | None] = mapped_column(Text)
    founder_gain: Mapped[str | None] = mapped_column(Text)
    my_gain: Mapped[str | None] = mapped_column(Text)
    experiment: Mapped[str | None] = mapped_column(Text)
    why_they_care: Mapped[str | None] = mapped_column(Text)
    difficulty: Mapped[str] = mapped_column(Text, default="medium", server_default="medium")
    effort_hours: Mapped[int | None] = mapped_column(Integer)
    # 1 weak, 2 fair, 3 strong: how much it matters to the business, and how well it matches what you do.
    value_fit: Mapped[int] = mapped_column(SmallInteger, default=2, server_default="2")
    skill_fit: Mapped[int] = mapped_column(SmallInteger, default=2, server_default="2")
    status: Mapped[str] = mapped_column(Text, default="idea", server_default="idea")
    actor: Mapped[str] = mapped_column(Text, default="user", server_default="user")


class FounderSettings(TimestampMixin, Base):
    __tablename__ = "founder_settings"
    __table_args__ = (CheckConstraint("hours_per_week between 1 and 60", name="hours_per_week"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    offer: Mapped[str | None] = mapped_column(Text)  # what you can do, in your own words
    hours_per_week: Mapped[int] = mapped_column(SmallInteger, default=6, server_default="6")
    avoid_companies: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))

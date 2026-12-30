"""Founder intelligence: who founded what, what is known about it with its source, ideas, and the collaboration pipeline.

- founders: one record per person, a connection (contact_id) or someone found outside the network.
- founder_findings: one sourced statement each; replaced, never edited.
- founder_ideas: up to three ways to be useful, as hypotheses.
- founder_settings: what you offer, your hours, and companies to leave out.
- activities gains founder_id; enrichment_runs.kind gains 'founder_research' and 'founder_discovery'.

Only adds: no existing row is changed. Going back drops the four tables and founder runs, and keeps activities.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUNS_BEFORE = "'company_research', 'profile_lookup', 'saved_posts'"
RUNS = RUNS_BEFORE + ", 'founder_research', 'founder_discovery'"


def _kinds(kinds: str) -> None:
    name = op.f("ck_enrichment_runs_kind")
    op.drop_constraint(name, "enrichment_runs", type_="check")
    op.create_check_constraint(name, "enrichment_runs", f"kind in ({kinds})")


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _owner(**kwargs: bool) -> sa.Column[object]:
    return sa.Column(
        "owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, **kwargs
    )


def _times() -> list[sa.Column[object]]:
    return [
        sa.Column(c, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        for c in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "founders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _owner(),
        sa.Column("contact_id", sa.Uuid(), sa.ForeignKey("contacts.id", ondelete="CASCADE")),
        sa.Column("origin", sa.Text(), nullable=False),
        *[
            sa.Column(c, sa.Text())
            for c in ("profile_key", "name", "headline", "company_name", "profile_url", "country", "city")
        ],
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("status_source", sa.Text(), nullable=False, server_default="title"),
        sa.Column("status_reason", sa.Text()),
        sa.Column("role", sa.Text(), nullable=False, server_default="founder"),
        *[
            sa.Column(c, sa.Text())
            for c in ("website", "industry", "venture_type", "company_stage", "business_model")
        ],
        sa.Column("research_status", sa.Text(), nullable=False, server_default="none"),
        sa.Column("researched_at", sa.DateTime(timezone=True)),
        sa.Column("stage", sa.Text(), nullable=False, server_default="discovered"),
        sa.Column("stage_changed_at", sa.DateTime(timezone=True)),
        sa.Column("off_limits_reason", sa.Text()),
        sa.Column("off_limits_source", sa.Text()),
        sa.Column("next_action", sa.Text()),
        sa.Column("next_action_on", sa.Date()),
        sa.Column("notes", sa.Text()),
        sa.Column("plan", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'")),
        *[
            sa.Column(c, sa.SmallInteger(), nullable=False, server_default="0")
            for c in ("score", "opportunity_score", "relationship_score")
        ],
        sa.Column("tier", sa.SmallInteger()),
        sa.Column("score_detail", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'")),
        *_times(),
        _check("founders", "origin", "origin in ('connection', 'discovery')"),
        _check("founders", "status", "status in ('confirmed', 'claimed', 'potential', 'not_founder')"),
        _check("founders", "status_source", "status_source in ('title', 'research', 'user')"),
        _check(
            "founders",
            "role",
            "role in ('founder', 'co_founder', 'technical_founder', 'owner', 'chief_executive', "
            "'managing_director', 'entrepreneur', 'other')",
        ),
        _check(
            "founders", "research_status", "research_status in ('none', 'queued', 'done', 'insufficient')"
        ),
        _check(
            "founders",
            "stage",
            "stage in ('discovered', 'researching', 'research_completed', 'opportunity_identified', "
            "'contribution_prepared', 'ready_for_engagement', 'relationship_started', 'discussion_ongoing', "
            "'collaboration_proposed', 'collaboration_active', 'nurture', 'closed')",
        ),
        _check(
            "founders",
            "company_stage",
            "company_stage is null or company_stage in ('idea', 'early', 'growing', 'established')",
        ),
        _check(
            "founders",
            "venture_type",
            "venture_type is null or venture_type in ('startup', 'agency', 'small_business', 'solo', "
            "'community', 'established')",
        ),
        _check(
            "founders",
            "business_model",
            "business_model is null or business_model in ('saas', 'services', 'marketplace', 'ecommerce', "
            "'consumer', 'community', 'other')",
        ),
        _check("founders", "tier", "tier is null or tier between 1 and 4"),
        _check("founders", "has_name", "contact_id is not null or name is not null"),
        _check(
            "founders",
            "off_limits_source",
            "off_limits_source is null or off_limits_source in ('list', 'user')",
        ),
    )
    op.create_index(op.f("ix_founders_contact_id"), "founders", ["contact_id"])
    for column in ("contact_id", "profile_key"):
        op.create_index(
            f"uq_founders_owner_{column.removesuffix('_id')}",
            "founders",
            ["owner_id", column],
            unique=True,
            postgresql_where=sa.text(f"{column} IS NOT NULL"),
        )
    op.create_index("ix_founders_owner_stage", "founders", ["owner_id", "stage"])
    op.create_index("ix_founders_owner_score", "founders", ["owner_id", "score"])

    op.create_table(
        "founder_findings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _owner(),
        sa.Column("founder_id", sa.Uuid(), sa.ForeignKey("founders.id", ondelete="CASCADE"), nullable=False),
        *[sa.Column(c, sa.Text(), nullable=False) for c in ("topic", "statement", "kind", "confidence")],
        *[sa.Column(c, sa.Text()) for c in ("source_url", "source_type", "excerpt")],
        sa.Column("happened_on", sa.Date()),
        sa.Column("accessed_on", sa.Date(), nullable=False, server_default=sa.func.current_date()),
        sa.Column("actor", sa.Text(), nullable=False, server_default="user"),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _check(
            "founder_findings",
            "topic",
            "topic in ('company', 'product', 'customers', 'problem', 'difference', 'business_model', "
            "'technology', 'stage', 'momentum', 'priorities', 'challenge', 'headquarters', 'market', "
            "'background', 'ventures', 'interests', 'public_work')",
        ),
        _check("founder_findings", "kind", "kind in ('fact', 'inference')"),
        _check("founder_findings", "confidence", "confidence in ('high', 'medium', 'low')"),
        _check(
            "founder_findings",
            "source_type",
            "source_type is null or source_type in ('website', 'product_page', 'linkedin', 'interview', "
            "'news', 'case_study', 'blog', 'github', 'docs', 'job_post', 'directory', 'own_knowledge', 'other')",
        ),
        _check("founder_findings", "actor", "actor in ('user', 'agent', 'assistant')"),
        _check(
            "founder_findings",
            "fact_has_source",
            "kind = 'inference' or source_url is not null or source_type = 'own_knowledge'",
        ),
    )
    op.create_index(op.f("ix_founder_findings_owner_id"), "founder_findings", ["owner_id"])
    op.create_index(
        "ix_founder_findings_current",
        "founder_findings",
        ["founder_id", "topic"],
        postgresql_where=sa.text("superseded_at IS NULL"),
    )

    op.create_table(
        "founder_ideas",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _owner(),
        sa.Column("founder_id", sa.Uuid(), sa.ForeignKey("founders.id", ondelete="CASCADE"), nullable=False),
        *[sa.Column(c, sa.Text(), nullable=False) for c in ("kind", "title", "what")],
        *[sa.Column(c, sa.Text()) for c in ("why_it_matters", "evidence")],
        sa.Column("finding_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'")),
        *[
            sa.Column(c, sa.Text())
            for c in ("skills", "founder_gain", "my_gain", "experiment", "why_they_care")
        ],
        sa.Column("difficulty", sa.Text(), nullable=False, server_default="medium"),
        sa.Column("effort_hours", sa.Integer()),
        sa.Column("value_fit", sa.SmallInteger(), nullable=False, server_default="2"),
        sa.Column("skill_fit", sa.SmallInteger(), nullable=False, server_default="2"),
        sa.Column("status", sa.Text(), nullable=False, server_default="idea"),
        sa.Column("actor", sa.Text(), nullable=False, server_default="user"),
        *_times(),
        _check("founder_ideas", "kind", "kind in ('technical', 'product', 'strategic')"),
        _check("founder_ideas", "status", "status in ('idea', 'preparing', 'ready', 'shared', 'dropped')"),
        _check("founder_ideas", "difficulty", "difficulty in ('low', 'medium', 'high')"),
        _check("founder_ideas", "fit", "value_fit between 1 and 3 and skill_fit between 1 and 3"),
        _check("founder_ideas", "effort_hours", "effort_hours is null or effort_hours between 1 and 200"),
        _check("founder_ideas", "actor", "actor in ('user', 'agent', 'assistant')"),
    )
    op.create_index(op.f("ix_founder_ideas_owner_id"), "founder_ideas", ["owner_id"])
    op.create_index("ix_founder_ideas_founder", "founder_ideas", ["founder_id"])

    op.create_table(
        "founder_settings",
        _owner(primary_key=True),
        sa.Column("offer", sa.Text()),
        sa.Column("hours_per_week", sa.SmallInteger(), nullable=False, server_default="6"),
        sa.Column("avoid_companies", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'")),
        *_times(),
        _check("founder_settings", "hours_per_week", "hours_per_week between 1 and 60"),
    )

    op.add_column("activities", sa.Column("founder_id", sa.Uuid()))
    op.create_foreign_key(
        op.f("fk_activities_founder_id_founders"),
        "activities",
        "founders",
        ["founder_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_activities_founder_id"), "activities", ["founder_id"])
    _kinds(RUNS)


def downgrade() -> None:
    op.execute("DELETE FROM enrichment_runs WHERE kind in ('founder_research', 'founder_discovery')")
    _kinds(RUNS_BEFORE)
    op.drop_column("activities", "founder_id")
    for table in ("founder_settings", "founder_ideas", "founder_findings", "founders"):
        op.drop_table(table)

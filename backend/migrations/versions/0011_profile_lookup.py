"""Profile lookup: when a contact's public profile was looked up, and runs that work through contacts.

- contacts.profile_looked_up_at: set when Bright Data answered for the person (found or not), so a lookup isn't
  paid for twice unless you ask to redo it.
- enrichment_runs.company_ids is renamed item_ids (kept as is): a run now works through companies (company
  research) or contacts (profile lookup); kind gains 'profile_lookup'.
- usage_events.kind gains 'profile': one event per profile Bright Data collected.

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("contacts", sa.Column("profile_looked_up_at", sa.DateTime(timezone=True), nullable=True))
    op.alter_column("enrichment_runs", "company_ids", new_column_name="item_ids")
    op.drop_constraint(op.f("ck_enrichment_runs_kind"), "enrichment_runs", type_="check")
    op.create_check_constraint(
        op.f("ck_enrichment_runs_kind"), "enrichment_runs", "kind in ('company_research', 'profile_lookup')"
    )
    op.drop_constraint(op.f("ck_usage_events_kind"), "usage_events", type_="check")
    op.create_check_constraint(
        op.f("ck_usage_events_kind"), "usage_events", "kind in ('model', 'search', 'profile')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM usage_events WHERE kind = 'profile'")
    op.drop_constraint(op.f("ck_usage_events_kind"), "usage_events", type_="check")
    op.create_check_constraint(op.f("ck_usage_events_kind"), "usage_events", "kind in ('model', 'search')")
    op.execute("DELETE FROM enrichment_runs WHERE kind = 'profile_lookup'")
    op.drop_constraint(op.f("ck_enrichment_runs_kind"), "enrichment_runs", type_="check")
    op.create_check_constraint(
        op.f("ck_enrichment_runs_kind"), "enrichment_runs", "kind in ('company_research')"
    )
    op.alter_column("enrichment_runs", "item_ids", new_column_name="company_ids")
    op.drop_column("contacts", "profile_looked_up_at")

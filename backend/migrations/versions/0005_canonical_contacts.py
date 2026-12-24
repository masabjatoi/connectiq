"""Phase 6: canonical CRM records.

Adds one permanent contact per person (owner + normalized profile URL) and one company per normalized company name,
import batches (import history that survives deleting a file), facts with provenance and evidence, and an append-only
audit log. Import rows (`connections`), saved details (`people`) and contact history (`contact_events`) are linked
to their contact by foreign key. Nothing existing is changed or removed: original import rows stay as they are.

Backfill: one batch per completed job (in upload order, counting new and known people), companies from the
distinct company keys, contacts from every profile key in connections, saved details and contact history, each
contact pointed at its newest import row, and saved country/location turned into facts. Those are recorded as
`manual` / `unverified`: Phase 5 can't tell a typed value from one imported from a file, so none is claimed verified.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-19
"""

import json
import secrets
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIELDS = ("position", "company", "email", "country", "city")
FACT_STATUSES = ("manually_verified", "verified", "unverified", "inferred", "unknown")
SOURCES = ("import", "user_file", "manual", "inference", "research", "llm", "provider", "archive")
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


def _uuid7() -> uuid.UUID:
    # A frozen copy of app.db.base.uuid7 (migrations never import application code).
    millis = time.time_ns() // 1_000_000
    value = (millis << 80) | (secrets.randbits(12) << 64) | secrets.randbits(62)
    value = (value & ~(0xF << 76)) | (0x7 << 76)
    value = (value & ~(0x3 << 62)) | (0x2 << 62)
    return uuid.UUID(int=value)


def _timestamps() -> list[sa.Column[Any]]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _owner(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["owner_id"], ["users.id"], name=op.f(f"fk_{table}_owner_id_users"), ondelete="CASCADE"
    )


def _create_tables() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("company_key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("website", sa.Text(), nullable=True),
        sa.Column("domain", sa.Text(), nullable=True),
        sa.Column("hq_country", sa.Text(), nullable=True),
        sa.Column("industry", sa.Text(), nullable=True),
        sa.Column("size_band", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("careers_url", sa.Text(), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        _owner("companies"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_companies")),
        sa.UniqueConstraint("owner_id", "company_key", name="uq_companies_owner_key"),
    )
    op.create_index(op.f("ix_companies_owner_id"), "companies", ["owner_id"])

    op.create_table(
        "import_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), server_default="connections", nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("source_filename", sa.Text(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), server_default="applied", nullable=False),
        sa.Column("rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("contacts_new", sa.Integer(), server_default="0", nullable=False),
        sa.Column("contacts_existing", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_unlinked", sa.Integer(), server_default="0", nullable=False),
        sa.Column("changes", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_in("kind", BATCH_KINDS), name=op.f("ck_import_batches_kind")),
        sa.CheckConstraint("status in ('applied', 'removed')", name=op.f("ck_import_batches_status")),
        _owner("import_batches"),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["processing_jobs.id"],
            name=op.f("fk_import_batches_job_id_processing_jobs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_batches")),
        sa.UniqueConstraint("job_id", name=op.f("uq_import_batches_job_id")),
    )
    op.create_index(op.f("ix_import_batches_owner_id"), "import_batches", ["owner_id"])

    op.create_table(
        "contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("profile_key", sa.Text(), nullable=True),
        sa.Column("profile_url", sa.Text(), nullable=True),
        sa.Column("first_name", sa.Text(), nullable=True),
        sa.Column("last_name", sa.Text(), nullable=True),
        sa.Column("full_name", sa.Text(), nullable=True),
        sa.Column("position", sa.Text(), nullable=True),
        sa.Column("company_name", sa.Text(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("country", sa.Text(), nullable=True),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column("field_status", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("connected_on", sa.Date(), nullable=True),
        sa.Column("latest_connection_id", sa.Uuid(), nullable=True),
        sa.Column("first_seen_batch_id", sa.Uuid(), nullable=True),
        sa.Column("last_seen_batch_id", sa.Uuid(), nullable=True),
        sa.Column("search_text", sa.Text(), server_default="", nullable=False),
        *_timestamps(),
        _owner("contacts"),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_contacts_company_id_companies"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["first_seen_batch_id"],
            ["import_batches.id"],
            name=op.f("fk_contacts_first_seen_batch_id_import_batches"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["last_seen_batch_id"],
            ["import_batches.id"],
            name=op.f("fk_contacts_last_seen_batch_id_import_batches"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contacts")),
    )
    op.create_index(op.f("ix_contacts_owner_id"), "contacts", ["owner_id"])
    op.create_index(
        "uq_contacts_owner_profile_key",
        "contacts",
        ["owner_id", "profile_key"],
        unique=True,
        postgresql_where=sa.text("profile_key IS NOT NULL"),
    )
    op.create_index("ix_contacts_owner_company", "contacts", ["owner_id", "company_id"])
    op.create_index("ix_contacts_owner_country", "contacts", ["owner_id", sa.text("lower(country)")])
    op.create_index(
        "ix_contacts_search",
        "contacts",
        ["search_text"],
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )

    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column(
            "retrieved_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(_in("kind", EVIDENCE_KINDS), name=op.f("ck_evidence_kind")),
        _owner("evidence"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence")),
    )
    op.create_index(op.f("ix_evidence_owner_id"), "evidence", ["owner_id"])

    op.create_table(
        "contact_facts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=True),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("actor", sa.Text(), server_default="user", nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(_in("field", FIELDS), name=op.f("ck_contact_facts_field")),
        sa.CheckConstraint(_in("status", FACT_STATUSES), name=op.f("ck_contact_facts_status")),
        sa.CheckConstraint(_in("source", SOURCES), name=op.f("ck_contact_facts_source")),
        sa.CheckConstraint(
            "confidence is null or (confidence >= 0 and confidence <= 1)",
            name=op.f("ck_contact_facts_confidence"),
        ),
        sa.CheckConstraint(
            "source not in ('inference', 'llm') or status = 'inferred'",
            name=op.f("ck_contact_facts_guess_is_inferred"),
        ),
        sa.CheckConstraint("status = 'unknown' or value is not null", name=op.f("ck_contact_facts_value")),
        _owner("contact_facts"),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_contact_facts_contact_id_contacts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence.id"],
            name=op.f("fk_contact_facts_evidence_id_evidence"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contact_facts")),
    )
    op.create_index(op.f("ix_contact_facts_owner_id"), "contact_facts", ["owner_id"])
    op.create_index(
        "ix_contact_facts_current",
        "contact_facts",
        ["contact_id", "field"],
        postgresql_where=sa.text("superseded_at IS NULL"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("changes", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        _owner("audit_logs"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(
        "ix_audit_logs_entity", "audit_logs", ["owner_id", "entity_type", "entity_id", "created_at"]
    )

    op.add_column("connections", sa.Column("contact_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_connections_contact_id_contacts"),
        "connections",
        "contacts",
        ["contact_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_connections_contact_id"), "connections", ["contact_id"])
    op.create_foreign_key(
        "fk_contacts_latest_connection",
        "contacts",
        "connections",
        ["latest_connection_id"],
        ["id"],
        ondelete="SET NULL",
    )
    for table in ("people", "contact_events"):
        op.add_column(table, sa.Column("contact_id", sa.Uuid(), nullable=True))


_REPOINT_SQL = """
WITH ranked AS (
    SELECT c.contact_id,
           first_value(c.id) OVER w_desc AS latest_id,
           first_value(b.id) OVER w_desc AS last_batch,
           first_value(b.id) OVER w_asc AS first_batch,
           row_number() OVER w_desc AS rn
    FROM connections c
    JOIN processing_jobs j ON j.id = c.job_id AND j.status = 'completed'
    JOIN uploads u ON u.id = j.upload_id
    LEFT JOIN import_batches b ON b.job_id = j.id
    WHERE c.contact_id IS NOT NULL
    WINDOW w_desc AS (PARTITION BY c.contact_id ORDER BY u.created_at DESC, j.id DESC),
           w_asc AS (PARTITION BY c.contact_id ORDER BY u.created_at ASC, j.id ASC
                     ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
)
UPDATE contacts SET latest_connection_id = ranked.latest_id,
                    last_seen_batch_id = ranked.last_batch,
                    first_seen_batch_id = ranked.first_batch
FROM ranked
WHERE contacts.id = ranked.contact_id AND ranked.rn = 1
"""


def _url_for_key(key: str) -> str:
    from urllib.parse import quote

    prefix, _, slug = key.partition("/")
    return f"https://www.linkedin.com/{prefix}/{quote(slug, safe='-_.~')}"


def _backfill() -> None:
    conn = op.get_bind()

    # Import batches: one per completed job, in upload order per owner, counting new and already known people.
    jobs = conn.execute(
        sa.text(
            "SELECT j.id, j.owner_id, j.finished_at, u.original_filename, u.created_at AS uploaded_at"
            " FROM processing_jobs j JOIN uploads u ON u.id = j.upload_id"
            " WHERE j.status = 'completed' ORDER BY j.owner_id, u.created_at, j.id"
        )
    ).all()
    seen: dict[Any, set[str]] = defaultdict(set)
    batches = []
    for job in jobs:
        stats = conn.execute(
            sa.text(
                "SELECT count(*) AS n, count(*) FILTER (WHERE profile_key IS NULL) AS unlinked,"
                " array_remove(array_agg(DISTINCT profile_key), NULL) AS keys"
                " FROM connections WHERE job_id = :j"
            ),
            {"j": job.id},
        ).one()
        keys = set(stats.keys or [])
        known = seen[job.owner_id]
        batches.append(
            {
                "id": _uuid7(),
                "owner_id": job.owner_id,
                "job_id": job.id,
                "source_filename": job.original_filename,
                "uploaded_at": job.uploaded_at,
                "rows": stats.n,
                "contacts_new": len(keys - known),
                "contacts_existing": len(keys & known),
                "rows_unlinked": stats.unlinked,
                "applied_at": job.finished_at or job.uploaded_at,
            }
        )
        known.update(keys)
    if batches:
        conn.execute(
            sa.text(
                "INSERT INTO import_batches (id, owner_id, kind, job_id, source_filename, uploaded_at, status, rows,"
                " contacts_new, contacts_existing, rows_unlinked, applied_at) VALUES (:id, :owner_id, 'connections',"
                " :job_id, :source_filename, :uploaded_at, 'applied', :rows, :contacts_new, :contacts_existing,"
                " :rows_unlinked, :applied_at)"
            ),
            batches,
        )

    # Companies: one per owner and company key, named by the most common spelling.
    spellings: dict[tuple[Any, str], Counter[str]] = defaultdict(Counter)
    for owner, key, name, n in conn.execute(
        sa.text(
            "SELECT owner_id, company_key, company, count(*) FROM connections"
            " WHERE company_key IS NOT NULL AND company IS NOT NULL GROUP BY owner_id, company_key, company"
        )
    ).all():
        spellings[(owner, key)][name] += n
    companies = [
        {"id": _uuid7(), "owner_id": owner, "key": key, "name": c.most_common(1)[0][0]}
        for (owner, key), c in spellings.items()
    ]
    if companies:
        conn.execute(
            sa.text(
                "INSERT INTO companies (id, owner_id, company_key, name) VALUES (:id, :owner_id, :key, :name)"
            ),
            companies,
        )

    # Contacts: every profile key in import rows, saved details and contact history.
    keys = conn.execute(
        sa.text(
            "SELECT owner_id, profile_key FROM connections WHERE profile_key IS NOT NULL"
            " UNION SELECT owner_id, profile_key FROM people"
            " UNION SELECT owner_id, profile_key FROM contact_events"
        )
    ).all()
    contacts = [
        {"id": _uuid7(), "owner_id": owner, "key": key, "url": _url_for_key(key)} for owner, key in keys
    ]
    if contacts:
        conn.execute(
            sa.text(
                "INSERT INTO contacts (id, owner_id, profile_key, profile_url) VALUES (:id, :owner_id, :key, :url)"
            ),
            contacts,
        )

    for table in ("connections", "people", "contact_events"):
        conn.execute(
            sa.text(
                f"UPDATE {table} t SET contact_id = ct.id FROM contacts ct"  # noqa: S608 - fixed table names
                " WHERE ct.owner_id = t.owner_id AND ct.profile_key = t.profile_key"
            )
        )
    conn.execute(sa.text(_REPOINT_SQL))

    # Resolved values from the newest import row (imported values are unverified; nothing is verified yet).
    conn.execute(
        sa.text(
            """
            UPDATE contacts ct SET
                first_name = c.first_name, last_name = c.last_name, full_name = c.full_name,
                profile_url = coalesce(c.profile_url, ct.profile_url),
                position = nullif(c.position, ''), company_name = nullif(c.company, ''),
                email = nullif(c.email, ''), connected_on = c.connected_on,
                company_id = co.id
            FROM connections c
            LEFT JOIN companies co ON co.owner_id = c.owner_id AND co.company_key = c.company_key
            WHERE c.id = ct.latest_connection_id
            """
        )
    )

    # Saved country and location become facts (manual, unverified), and the contact shows them.
    for field, column in (("country", "country"), ("city", "location")):
        conn.execute(
            sa.text(
                "INSERT INTO contact_facts (id, owner_id, contact_id, field, value, status, source, note, actor,"
                f" observed_at) SELECT gen_random_uuid(), owner_id, contact_id, '{field}', {column}, 'unverified',"
                " 'manual', 'Carried over from saved details (Phase 5)', 'system', updated_at"
                f" FROM people WHERE nullif(trim({column}), '') IS NOT NULL"
            )
        )
        conn.execute(
            sa.text(
                f"UPDATE contacts ct SET {field} = p.{column} FROM people p"
                f" WHERE p.contact_id = ct.id AND nullif(trim(p.{column}), '') IS NOT NULL"
            )
        )

    def state(column: str) -> str:
        return f"CASE WHEN {column} IS NULL THEN 'unknown' ELSE 'unverified' END"

    conn.execute(
        sa.text(
            "UPDATE contacts SET field_status = jsonb_build_object("
            f"'position', {state('position')}, 'company', {state('company_name')}, 'email', {state('email')},"
            f" 'country', {state('country')}, 'city', {state('city')}),"
            " search_text = lower(concat_ws(' ', full_name, company_name, position))"
        )
    )

    for owner, n in conn.execute(sa.text("SELECT owner_id, count(*) FROM contacts GROUP BY owner_id")).all():
        conn.execute(
            sa.text(
                "INSERT INTO audit_logs (id, owner_id, actor, action, entity_type, changes)"
                " VALUES (:id, :owner, 'system', 'migration.0005', 'contact', CAST(:changes AS jsonb))"
            ),
            {"id": _uuid7(), "owner": owner, "changes": json.dumps({"contacts_created": n})},
        )


def upgrade() -> None:
    _create_tables()
    _backfill()
    for table in ("people", "contact_events"):
        op.alter_column(table, "contact_id", nullable=False)
        op.create_foreign_key(
            op.f(f"fk_{table}_contact_id_contacts"),
            table,
            "contacts",
            ["contact_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_unique_constraint(op.f("uq_people_contact_id"), "people", ["contact_id"])
    op.create_index(op.f("ix_contact_events_contact_id"), "contact_events", ["contact_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_contact_events_contact_id"), table_name="contact_events")
    op.drop_constraint(op.f("uq_people_contact_id"), "people", type_="unique")
    for table in ("people", "contact_events"):
        op.drop_constraint(op.f(f"fk_{table}_contact_id_contacts"), table, type_="foreignkey")
        op.drop_column(table, "contact_id")
    op.drop_constraint("fk_contacts_latest_connection", "contacts", type_="foreignkey")
    op.drop_index(op.f("ix_connections_contact_id"), table_name="connections")
    op.drop_constraint(op.f("fk_connections_contact_id_contacts"), "connections", type_="foreignkey")
    op.drop_column("connections", "contact_id")
    op.drop_table("audit_logs")
    op.drop_table("contact_facts")
    op.drop_table("evidence")
    op.drop_table("contacts")
    op.drop_table("import_batches")
    op.drop_table("companies")

"""Migration 0002 on a database that already holds results from before Phase 2."""

import os
import subprocess
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import get_settings

SCRATCH_DB = "connectiq_migration_test"


@pytest.fixture
def scratch_url(settings_override: Callable[..., None]) -> Iterator[str]:
    base = get_settings().database_url.rsplit("/", 1)[0]
    admin = create_engine(base + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {SCRATCH_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {SCRATCH_DB}"))
    url = f"{base}/{SCRATCH_DB}"
    settings_override(database_url=url)
    yield url
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {SCRATCH_DB} WITH (FORCE)"))
    admin.dispose()


def _insert_old_results(url: str) -> dict[str, Any]:
    ids = {name: uuid.uuid4() for name in ("user", "upload", "job", "c1", "c2", "c3")}
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO users (id, email, password_hash) VALUES (:id, 'old@example.com', 'x')"),
            {"id": ids["user"]},
        )
        conn.execute(
            text(
                "INSERT INTO uploads (id, owner_id, original_filename, size_bytes, sha256, encoding, delimiter,"
                " header_row, columns, column_map, unknown_columns, warnings, data_rows)"
                " VALUES (:id, :owner, 'old.csv', 1, 'abc', 'utf-8', ',', 1, '[]', '{}', '[]', '[]', 3)"
            ),
            {"id": ids["upload"], "owner": ids["user"]},
        )
        conn.execute(
            text(
                "INSERT INTO processing_jobs (id, owner_id, upload_id, status) VALUES (:id, :o, :u, 'completed')"
            ),
            {"id": ids["job"], "o": ids["user"], "u": ids["upload"]},
        )
        for key, position, cats in (
            ("c1", "Head of Human Resources", ["hr_recruitment"]),
            ("c2", "Founder & CEO", ["founder", "c_level"]),
            ("c3", None, ["unknown"]),
        ):
            conn.execute(
                text(
                    "INSERT INTO connections (id, job_id, owner_id, row_number, position, categories, search_text)"
                    " VALUES (:id, :j, :o, 1, :p, :c, '')"
                ),
                {"id": ids[key], "j": ids["job"], "o": ids["user"], "p": position, "c": cats},
            )
    engine.dispose()
    return ids


def test_0002_backfills_existing_results_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    ids = _insert_old_results(scratch_url)

    command.upgrade(config, "0002")
    engine = create_engine(scratch_url)
    with engine.connect() as conn:
        rows = {
            r.id: r
            for r in conn.execute(
                text(
                    "SELECT id, seniority, auto_categories, categories, categories_overridden FROM connections"
                )
            )
        }
    assert rows[ids["c1"]].seniority == "director"
    assert rows[ids["c2"]].seniority == "executive"
    assert rows[ids["c3"]].seniority == "unknown"
    assert rows[ids["c2"]].auto_categories == ["founder", "c_level"] == rows[ids["c2"]].categories
    assert not any(r.categories_overridden for r in rows.values())

    command.downgrade(config, "0001")
    with engine.connect() as conn:
        columns = {
            r[0]
            for r in conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'connections'")
            )
        }
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
    engine.dispose()
    assert "seniority" not in columns and "auto_categories" not in columns
    assert "category_overrides" not in tables


def test_0003_backfills_company_keys_and_downgrade_removes_own_categories(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    ids = _insert_old_results(scratch_url)
    engine = create_engine(scratch_url)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE connections SET company = 'Acme (Pvt) Ltd' WHERE id = :id"), {"id": ids["c1"]}
        )
    command.upgrade(config, "0003")
    with engine.begin() as conn:
        key = conn.scalar(text("SELECT company_key FROM connections WHERE id = :id"), {"id": ids["c1"]})
        assert key == "acme"
        assert conn.scalar(text("SELECT rules_revision FROM users")) == 0
        # An own category on a fixed person and in the rules' answer.
        conn.execute(
            text(
                "UPDATE connections SET categories = ARRAY['c_0123456789'], categories_overridden = true,"
                " auto_categories = ARRAY['c_0123456789', 'founder', 'c_level'] WHERE id = :id"
            ),
            {"id": ids["c2"]},
        )
    command.downgrade(config, "0002")
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT categories, auto_categories, categories_overridden FROM connections WHERE id = :id"),
            {"id": ids["c2"]},
        ).one()
    engine.dispose()
    # Only the own category goes; the built-in "c_level" (which also starts with "c_") stays.
    assert row.auto_categories == ["founder", "c_level"]
    assert row.categories == ["founder", "c_level"] and row.categories_overridden is False


def test_0004_adds_people_without_touching_results_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    ids = _insert_old_results(scratch_url)
    command.upgrade(config, "0004")
    engine = create_engine(scratch_url)
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM connections")) == 3
        conn.execute(
            text(
                "INSERT INTO people (id, owner_id, profile_key, country) VALUES (:id, :owner, 'in/x', 'UK')"
            ),
            {"id": uuid.uuid4(), "owner": ids["user"]},
        )
        assert conn.scalar(text("SELECT status FROM people")) == "not_contacted"
    with engine.begin() as conn, pytest.raises(Exception, match="ck_people_status"):
        conn.execute(
            text(
                "INSERT INTO people (id, owner_id, profile_key, status) VALUES (:id, :owner, 'in/y', 'ghosted')"
            ),
            {"id": uuid.uuid4(), "owner": ids["user"]},
        )
    command.downgrade(config, "0003")
    with engine.connect() as conn:
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
        assert conn.scalar(text("SELECT count(*) FROM connections")) == 3
    engine.dispose()
    assert "people" not in tables and "contact_events" not in tables


def test_0005_builds_canonical_contacts_from_existing_data_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    ids = _insert_old_results(scratch_url)
    command.upgrade(config, "0004")
    engine = create_engine(scratch_url)
    with engine.begin() as conn:
        conn.execute(text("UPDATE processing_jobs SET finished_at = now()"))
        for key, slug, company in (("c1", "hr-head", "Acme (Pvt) Ltd"), ("c2", "founder", "ACME")):
            conn.execute(
                text(
                    "UPDATE connections SET profile_key = :k, profile_url = :u, full_name = :n, company = :c,"
                    " company_key = 'acme' WHERE id = :id"
                ),
                {
                    "k": f"in/{slug}",
                    "u": f"https://www.linkedin.com/in/{slug}",
                    "n": slug.title(),
                    "c": company,
                    "id": ids[key],
                },
            )
        for key, country in (("in/hr-head", "Pakistan"), ("in/only-saved", None)):
            conn.execute(
                text("INSERT INTO people (id, owner_id, profile_key, country) VALUES (:id, :o, :k, :c)"),
                {"id": uuid.uuid4(), "o": ids["user"], "k": key, "c": country},
            )
        conn.execute(
            text(
                "INSERT INTO contact_events (id, owner_id, profile_key, occurred_on, channel, direction)"
                " VALUES (:id, :o, 'in/hr-head', '2026-12-01', 'linkedin', 'outbound')"
            ),
            {"id": uuid.uuid4(), "o": ids["user"]},
        )

    command.upgrade(config, "0005")
    with engine.connect() as conn:
        contacts = {
            r.profile_key: r
            for r in conn.execute(
                text(
                    "SELECT profile_key, full_name, company_name, company_id, country, field_status,"
                    " latest_connection_id FROM contacts"
                )
            )
        }
        assert sorted(contacts) == ["in/founder", "in/hr-head", "in/only-saved"]
        hr = contacts["in/hr-head"]
        assert hr.latest_connection_id == ids["c1"] and hr.full_name == "Hr-Head"
        assert hr.country == "Pakistan" and hr.field_status["country"] == "unverified"
        assert hr.field_status["position"] == "unverified" and hr.field_status["email"] == "unknown"
        assert contacts["in/only-saved"].latest_connection_id is None
        assert conn.scalar(text("SELECT count(*) FROM companies")) == 1
        assert hr.company_id == contacts["in/founder"].company_id
        assert conn.scalar(text("SELECT name FROM companies")) in ("Acme (Pvt) Ltd", "ACME")
        assert (
            conn.scalar(text("SELECT count(*) FROM connections WHERE contact_id IS NULL")) == 1
        )  # c3: no URL
        batch = conn.execute(
            text("SELECT rows, contacts_new, rows_unlinked, status FROM import_batches")
        ).one()
        assert tuple(batch) == (3, 2, 1, "applied")
        fact = conn.execute(text("SELECT field, value, status, source FROM contact_facts")).one()
        assert tuple(fact) == ("country", "Pakistan", "unverified", "manual")
        assert conn.scalar(text("SELECT count(*) FROM people WHERE contact_id IS NULL")) == 0
        assert conn.scalar(text("SELECT count(*) FROM contact_events WHERE contact_id IS NULL")) == 0
        assert conn.scalar(text("SELECT action FROM audit_logs")) == "migration.0005"

    command.downgrade(config, "0004")
    with engine.connect() as conn:
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
        assert conn.scalar(text("SELECT count(*) FROM people")) == 2
        assert conn.scalar(text("SELECT count(*) FROM connections")) == 3
    engine.dispose()
    assert not tables & {"contacts", "companies", "import_batches", "contact_facts", "evidence", "audit_logs"}


def test_0006_adds_archive_tables_without_touching_contacts_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    ids = _insert_old_results(scratch_url)
    engine = create_engine(scratch_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE connections SET profile_key = 'in/hr-head', profile_url = 'https://www.linkedin.com/in/hr-head'"
                " WHERE id = :id"
            ),
            {"id": ids["c1"]},
        )
    command.upgrade(config, "0005")
    with engine.connect() as conn:
        before = conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()

    command.upgrade(config, "0006")
    with engine.connect() as conn:
        after = conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()
        assert after == before
        assert conn.execute(
            text("SELECT messages_sent, messages_received, last_message_at FROM contacts")
        ).all() == [(0, 0, None)] * len(before)
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
        assert {"archive_imports", "conversations", "messages", "invitations", "match_reviews"} <= tables

    command.downgrade(config, "0005")
    with engine.connect() as conn:
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
        columns = {
            r[0]
            for r in conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'contacts'")
            )
        }
        assert (
            conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all() == before
        )
    engine.dispose()
    assert not tables & {"archive_imports", "archive_files", "conversations", "messages", "invitations"}
    assert "messages_sent" not in columns


def test_0007_adds_priorities_tables_without_touching_contacts_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    _insert_old_results(scratch_url)
    command.upgrade(config, "0006")
    engine = create_engine(scratch_url)
    with engine.connect() as conn:
        before = conn.execute(
            text("SELECT id, full_name, field_status, messages_sent FROM contacts ORDER BY id")
        ).all()

    command.upgrade(config, "0007")
    with engine.connect() as conn:
        after = conn.execute(
            text("SELECT id, full_name, field_status, messages_sent FROM contacts ORDER BY id")
        ).all()
        assert after == before
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
        assert {"daily_objectives", "scoring_models", "score_runs", "contact_scores"} <= tables
        indexes = {
            r[0]
            for r in conn.execute(text("SELECT indexname FROM pg_indexes WHERE tablename = 'contact_scores'"))
        }
        assert {"uq_contact_scores_current", "ix_contact_scores_ranking"} <= indexes

    command.downgrade(config, "0006")
    with engine.connect() as conn:
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
        assert (
            conn.execute(
                text("SELECT id, full_name, field_status, messages_sent FROM contacts ORDER BY id")
            ).all()
            == before
        )
    engine.dispose()
    assert not tables & {"daily_objectives", "scoring_models", "score_runs", "contact_scores"}


def test_0008_adds_outreach_tables_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    _insert_old_results(scratch_url)
    command.upgrade(config, "0007")
    engine = create_engine(scratch_url)
    with engine.connect() as conn:
        before = conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()
    command.upgrade(config, "0008")
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all() == before
        )
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
        assert {"outreach_records", "outreach_messages"} <= tables
    command.downgrade(config, "0007")
    with engine.connect() as conn:
        tables = {
            r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        }
    engine.dispose()
    assert not tables & {"outreach_records", "outreach_messages"}


PHASE_10 = {
    "opportunities",
    "resume_versions",
    "interview_stages",
    "saved_items",
    "usage_events",
    "ranking_feedback",
}


def test_0009_adds_career_tables_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    _insert_old_results(scratch_url)
    command.upgrade(config, "0008")
    engine = create_engine(scratch_url)
    with engine.connect() as conn:
        before = conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()
    command.upgrade(config, "0009")

    def tables() -> set[str]:
        with engine.connect() as conn:
            return {
                r[0]
                for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
            }

    def outreach_columns() -> set[str]:
        with engine.connect() as conn:
            return {
                r[0]
                for r in conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns WHERE table_name = 'outreach_records'"
                    )
                )
            }

    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all() == before
        )
    assert tables() >= PHASE_10 and "opportunity_id" in outreach_columns()
    command.downgrade(config, "0008")
    try:
        assert not tables() & PHASE_10 and "opportunity_id" not in outreach_columns()
    finally:
        engine.dispose()


def test_0010_adds_company_research_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    _insert_old_results(scratch_url)
    command.upgrade(config, "0009")
    engine = create_engine(scratch_url)
    with engine.connect() as conn:
        before = conn.execute(text("SELECT id, name, industry, hq_country FROM companies ORDER BY id")).all()
    command.upgrade(config, "0010")

    def exists(name: str) -> bool:
        with engine.connect() as conn:
            return bool(conn.execute(text(f"SELECT to_regclass('public.{name}') IS NOT NULL")).scalar())

    try:
        with engine.connect() as conn:
            after = conn.execute(
                text("SELECT id, name, industry, hq_country FROM companies ORDER BY id")
            ).all()
            assert after == before
            assert (
                conn.execute(text("SELECT count(*) FROM companies WHERE field_status <> '{}'")).scalar() == 0
            )
        assert exists("company_facts") and exists("enrichment_runs")
        command.downgrade(config, "0009")
        assert not exists("company_facts") and not exists("enrichment_runs")
    finally:
        engine.dispose()


def test_0011_renames_run_items_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0010")
    engine = create_engine(scratch_url)
    try:
        with engine.begin() as conn:
            user = conn.execute(
                text(
                    "INSERT INTO users (id, email, password_hash) VALUES (gen_random_uuid(), 'm@example.com', 'x') RETURNING id"
                )
            ).scalar()
            conn.execute(
                text(
                    "INSERT INTO enrichment_runs (id, owner_id, company_ids, total) VALUES (gen_random_uuid(), :u, '[\"a\"]', 1)"
                ),
                {"u": user},
            )
        command.upgrade(config, "0011")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT item_ids FROM enrichment_runs")).scalar() == ["a"]
        command.downgrade(config, "0010")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT company_ids FROM enrichment_runs")).scalar() == ["a"]
    finally:
        engine.dispose()


def test_0012_adds_activities_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    _insert_old_results(scratch_url)
    command.upgrade(config, "0011")
    engine = create_engine(scratch_url)
    with engine.connect() as conn:
        before = conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()
    command.upgrade(config, "0012")

    def has_activities() -> bool:
        with engine.connect() as conn:
            return bool(conn.execute(text("SELECT to_regclass('public.activities') IS NOT NULL")).scalar())

    try:
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()
                == before
            )
        assert has_activities()
        command.downgrade(config, "0011")
        assert not has_activities()
    finally:
        engine.dispose()


def test_0013_adds_content_studio_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    _insert_old_results(scratch_url)
    command.upgrade(config, "0012")
    engine = create_engine(scratch_url)
    with engine.connect() as conn:
        before = conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()
    command.upgrade(config, "0013")

    def tables() -> set[str]:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE tablename IN ('content_posts', 'content_revisions')"
                )
            )
            return {r[0] for r in rows}

    try:
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT id, full_name, field_status FROM contacts ORDER BY id")).all()
                == before
            )
        assert tables() == {"content_posts", "content_revisions"}
        command.downgrade(config, "0012")
        assert tables() == set()
    finally:
        engine.dispose()


def test_0014_adds_the_linkedin_workspace_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0013")
    new = {
        "app_events",
        "linkedin_accounts",
        "linkedin_publications",
        "linkedin_publication_events",
        "extension_installations",
    }
    engine = create_engine(scratch_url)

    def tables() -> set[str]:
        with engine.connect() as conn:
            return {
                r[0]
                for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
            }

    try:
        before = tables()
        command.upgrade(config, "0014")
        assert tables() - before == new
        command.downgrade(config, "0013")
        assert tables() == before
        command.upgrade(config, "0014")  # and it can go forward again
        assert tables() - before == new
    finally:
        engine.dispose()


def test_0015_adds_saved_feed_and_follow_up_reason_and_downgrades(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0014")
    engine = create_engine(scratch_url)
    user, item, run = (str(uuid.uuid4()) for _ in range(3))

    def columns(table: str) -> set[str]:
        with engine.connect() as conn:
            return set(
                conn.scalars(
                    text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"),
                    {"t": table},
                )
            )

    try:
        items_before, outreach_before = columns("saved_items"), columns("outreach_records")
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO users (id, email, password_hash) VALUES (:u, 'a@example.com', 'x')"),
                {"u": user},
            )
            conn.execute(
                text(
                    "INSERT INTO saved_items (id, owner_id, kind, url, source, data)"
                    " VALUES (:i, :u, 'post', 'https://x.example', 'manual', '{}')"
                ),
                {"i": item, "u": user},
            )
        command.upgrade(config, "0015")
        assert columns("saved_items") - items_before == {"body", "content_status", "content_checked_at"}
        assert columns("outreach_records") - outreach_before == {"follow_up_reason"}
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO enrichment_runs (id, owner_id, kind, item_ids, total)"
                    " VALUES (:r, :u, 'saved_posts', '[]', 0)"
                ),
                {"r": run, "u": user},
            )
            conn.execute(
                text(
                    "INSERT INTO saved_media (id, owner_id, item_id, role, content_type, content)"
                    " VALUES (:r, :u, :i, 'image', 'image/png', 'x')"
                ),
                {"r": run, "u": user, "i": item},
            )
        command.downgrade(config, "0014")
        assert columns("saved_items") == items_before and columns("saved_media") == set()
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT url FROM saved_items")) == "https://x.example"
        command.upgrade(config, "0015")
    finally:
        engine.dispose()


def test_0016_adds_account_basics_and_keeps_existing_accounts_working(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0015")
    engine = create_engine(scratch_url)
    busy, empty = str(uuid.uuid4()), str(uuid.uuid4())
    try:
        with engine.begin() as conn:
            for user, address in ((busy, "a@example.com"), (empty, "b@example.com")):
                conn.execute(
                    text("INSERT INTO users (id, email, password_hash) VALUES (:u, :e, 'x')"),
                    {"u": user, "e": address},
                )
            conn.execute(
                text("INSERT INTO contacts (id, owner_id, full_name) VALUES (:i, :u, 'Ada')"),
                {"i": str(uuid.uuid4()), "u": busy},
            )
        command.upgrade(config, "0016")
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT id::text, setup_finished_at, email_verified_at, deletion_requested_at FROM users"
                )
            ).all()
        by_id = {r[0]: r for r in rows}
        # Someone who already has people isn't sent back to the start; nobody's address is called proven.
        assert by_id[busy][1] is not None and by_id[empty][1] is None
        assert all(r[2] is None and r[3] is None for r in rows)
        command.downgrade(config, "0015")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM users")) == 2
            assert conn.scalar(text("SELECT to_regclass('account_tokens')")) is None
        command.upgrade(config, "0016")
    finally:
        engine.dispose()


def test_0017_only_adds_founders_and_goes_back_cleanly(scratch_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0016")
    engine = create_engine(scratch_url)
    user, contact = str(uuid.uuid4()), str(uuid.uuid4())
    tables = ("founders", "founder_findings", "founder_ideas", "founder_settings")
    try:
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO users (id, email, password_hash) VALUES (:u, 'a@example.com', 'x')"),
                {"u": user},
            )
            conn.execute(
                text("INSERT INTO contacts (id, owner_id, full_name) VALUES (:i, :u, 'Ada')"),
                {"i": contact, "u": user},
            )
        command.upgrade(config, "0017")
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT count(*) FROM founders")) == 0
            for kind in ("company_research", "founder_research"):
                conn.execute(
                    text("INSERT INTO enrichment_runs (id, owner_id, kind) VALUES (:i, :u, :k)"),
                    {"i": str(uuid.uuid4()), "u": user, "k": kind},
                )
        command.downgrade(config, "0016")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT full_name FROM contacts")) == "Ada"
            # Runs of the kinds 0016 knows are kept.
            assert conn.scalars(text("SELECT kind FROM enrichment_runs")).all() == ["company_research"]
            assert not any(conn.scalar(text("SELECT to_regclass(:t)"), {"t": t}) for t in tables)
        command.upgrade(config, "0017")
    finally:
        engine.dispose()


def test_models_and_migrations_agree(scratch_url: str) -> None:
    """In a fresh process, as Alembic runs: a module missing from app.db.models would look like a table to drop."""
    env = {**os.environ, "DATABASE_URL": scratch_url}
    for args in (["upgrade", "head"], ["check"]):
        done = subprocess.run(["alembic", *args], env=env, capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, (done.stdout + done.stderr)[-2000:]

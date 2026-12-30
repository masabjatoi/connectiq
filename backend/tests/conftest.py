"""Tests run against a real PostgreSQL test database (built with Alembic) and a real Redis database."""

import os


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


# Point the app at the test database and a separate Redis database before any app module reads settings.
_BASE_URL = _env("DATABASE_URL", "postgresql+psycopg://connectiq:connectiq@localhost:5432/connectiq")
TEST_DB = _env("TEST_DATABASE_NAME", "connectiq_test")  # one per shard when shards run side by side
os.environ["DATABASE_URL"] = _BASE_URL.rsplit("/", 1)[0] + f"/{TEST_DB}"
os.environ["REDIS_URL"] = _env(
    "TEST_REDIS_URL", _env("REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0] + "/15"
)
os.environ["APP_ENV"] = "test"

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.core import tasks
from app.core.redis import get_redis
from app.db.session import get_engine
from app.main import app

TABLES = [
    "linkedin_publication_events",
    "linkedin_publications",
    "linkedin_accounts",
    "extension_installations",
    "app_events",
    "content_revisions",
    "content_posts",
    "enrichment_runs",
    "company_facts",
    "activities",
    "founder_findings",
    "founder_ideas",
    "founder_settings",
    "founders",
    "usage_events",
    "ranking_feedback",
    "interview_stages",
    "saved_media",
    "saved_items",
    "outreach_messages",
    "outreach_records",
    "opportunities",
    "resume_versions",
    "contact_scores",
    "score_runs",
    "scoring_models",
    "daily_objectives",
    "match_reviews",
    "messages",
    "invitations",
    "conversation_participants",
    "conversations",
    "archive_files",
    "archive_imports",
    "audit_logs",
    "contact_facts",
    "evidence",
    "contact_events",
    "people",
    "contacts",
    "companies",
    "import_batches",
    "row_issues",
    "category_overrides",
    "classification_rules",
    "custom_categories",
    "connections",
    "processing_jobs",
    "upload_contents",
    "uploads",
    "account_tokens",
    "user_sessions",
    "users",
]
CSRF = {"X-Requested-With": "ConnectIQ"}
PASSWORD = "correct horse battery staple"


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    admin = create_engine(_BASE_URL.rsplit("/", 1)[0] + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
    admin.dispose()
    command.upgrade(Config("alembic.ini"), "head")
    yield
    get_engine().dispose()


@pytest.fixture(scope="session")
def _wiped(_database: None) -> list[str]:
    """TABLES and every table that refers to them, directly or not: what TRUNCATE ... CASCADE would empty."""
    with get_engine().connect() as conn:
        return list(
            conn.scalars(
                text(
                    "WITH RECURSIVE t(oid) AS ("
                    " SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                    " WHERE n.nspname = 'public' AND c.relname = ANY(:names)"
                    " UNION SELECT k.conrelid FROM pg_constraint k JOIN t ON k.confrelid = t.oid"
                    " WHERE k.contype = 'f') SELECT oid::regclass::text FROM t ORDER BY 1"
                ),
                {"names": TABLES},
            )
        )


@pytest.fixture(autouse=True)
def _clean(_wiped: list[str]) -> Iterator[None]:
    """Empties only the tables a test used. TRUNCATE rewrites every table's files, about a second each time."""
    yield
    with get_engine().begin() as conn:
        used = conn.scalars(
            text(" UNION ALL ".join(f"SELECT '{t}' WHERE EXISTS (SELECT 1 FROM {t})" for t in _wiped))
        ).all()
        # All of them go, so the order (foreign keys) doesn't matter.
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        for t in used:
            conn.execute(text(f"DELETE FROM {t}"))
    get_redis().flushdb()
    tasks.set_sender_for_tests(None)


@pytest.fixture
def sent() -> Iterator[list[tuple[str, tuple[Any, ...]]]]:
    """Captures tasks that would have been sent to Celery."""
    captured: list[tuple[str, tuple[Any, ...]]] = []
    tasks.set_sender_for_tests(lambda name, args: captured.append((name, args)))
    yield captured


@pytest.fixture
def run_tasks() -> Iterator[list[tuple[str, tuple[Any, ...]]]]:
    """Like `sent`, but re-classification tasks also run at once, as the worker would run them."""
    from app.modules.rules import reclassify

    captured: list[tuple[str, tuple[Any, ...]]] = []

    def run(name: str, args: tuple[Any, ...]) -> None:
        captured.append((name, args))
        if name == "rules.reclassify":
            assert reclassify.run(uuid.UUID(args[0])) is not None

    tasks.set_sender_for_tests(run)
    yield captured


@pytest.fixture
def settings_override() -> Iterator[Callable[..., None]]:
    s = get_settings()
    saved: dict[str, Any] = {}

    def apply(**values: Any) -> None:
        for key, value in values.items():
            saved.setdefault(key, getattr(s, key))
            setattr(s, key, value)

    yield apply
    for key, value in saved.items():
        setattr(s, key, value)


def new_client() -> TestClient:
    client = TestClient(app)
    client.headers.update(CSRF)
    return client


@pytest.fixture
def client() -> TestClient:
    return new_client()


def sign_up(client: TestClient, email: str = "owner@example.com") -> dict[str, Any]:
    response = client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


@pytest.fixture
def user_client(client: TestClient) -> TestClient:
    sign_up(client)
    return client

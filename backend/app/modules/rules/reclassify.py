"""Re-classify all of one user's results with their current ruleset.

Runs after every change to the user's rules or categories, and when a job is found classified with an older
built-in rules version. Works per distinct title (a title always gets the same answer), then updates every
connection in one statement. People the user fixed keep their fix; only `auto_categories` and `seniority`
change for them. Idempotent; a transaction-level advisory lock keeps two runs for the same user apart.
"""

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.session import unit_of_work
from app.modules.connections import overrides
from app.modules.connections.models import Connection
from app.modules.jobs.models import ProcessingJob
from app.modules.rules.service import load_ruleset

log = get_logger(__name__)
BATCH = 2000

_UPDATE = text(
    """
    UPDATE connections AS c
    SET auto_categories = t.cats,
        seniority = t.level,
        categories = CASE WHEN c.categories_overridden THEN c.categories ELSE t.cats END
    FROM reclassify_titles AS t
    WHERE c.owner_id = :owner AND c.position = t.position
      AND (c.auto_categories IS DISTINCT FROM t.cats
           OR c.seniority IS DISTINCT FROM t.level
           OR (NOT c.categories_overridden AND c.categories IS DISTINCT FROM t.cats))
    """
)


def _lock(session: Session, owner_id: uuid.UUID) -> bool:
    got = session.scalar(
        text("SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"reclassify:{owner_id}"}
    )
    return bool(got)


def run_in(session: Session, owner_id: uuid.UUID) -> int | None:
    """Re-classify inside the caller's transaction. Returns rows changed, or None if another run holds the lock."""
    if not _lock(session, owner_id):
        return None
    # Lock the completed jobs first: a job that completes while this runs keeps its own version and is checked later.
    jobs = list(
        session.scalars(
            select(ProcessingJob)
            .where(ProcessingJob.owner_id == owner_id, ProcessingJob.status == "completed")
            .with_for_update()
        )
    )
    ruleset = load_ruleset(session, owner_id)
    positions = session.scalars(
        select(Connection.position)
        .where(Connection.owner_id == owner_id, Connection.position.is_not(None))
        .distinct()
    ).all()
    session.execute(
        text(
            "CREATE TEMP TABLE IF NOT EXISTS reclassify_titles"
            " (position text PRIMARY KEY, cats text[] NOT NULL, level text NOT NULL) ON COMMIT DROP"
        )
    )
    session.execute(text("TRUNCATE reclassify_titles"))
    rows = []
    for position in positions:
        result = ruleset.classify(position)
        rows.append({"position": position, "cats": list(result.categories), "level": result.seniority})
    for start in range(0, len(rows), BATCH):
        session.execute(
            text("INSERT INTO reclassify_titles (position, cats, level) VALUES (:position, :cats, :level)"),
            rows[start : start + BATCH],
        )
    changed = session.execute(_UPDATE, {"owner": owner_id}).rowcount or 0  # type: ignore[attr-defined]
    overrides.recount(session, [j.id for j in jobs])
    for job in jobs:
        job.rules_version = ruleset.version
    log.info("rules.reclassified", titles=len(rows), rows_changed=changed, jobs=len(jobs))
    return int(changed)


def run(owner_id: uuid.UUID) -> int | None:
    with unit_of_work() as session:
        return run_in(session, owner_id)

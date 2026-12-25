"""Delete an account and everything it owns.

The request closes the account at once: every sign-in and extension stops working, planned LinkedIn posts are
cancelled, the LinkedIn connection is forgotten and running lookups stop. The worker then deletes the rows, which
takes seconds for a large network. Every owned table refers to the user with ON DELETE CASCADE, so one DELETE
removes them all. An hourly sweep picks up a deletion whose task was lost.
"""

import uuid
from datetime import UTC, datetime

from redis import Redis
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.tasks import enqueue_after_commit, send_task
from app.db.session import unit_of_work
from app.modules.auth import links, service
from app.modules.auth.models import AccountToken, User, UserSession
from app.modules.enrichment import service as enrichment
from app.modules.extension import service as extension
from app.modules.linkedin import service as linkedin

log = get_logger(__name__)
TASK = "auth.delete_account"


def request(db: Session, redis: Redis, user: User, password: str, client_ip: str) -> None:
    service.check_password(redis, user, password, client_ip)
    now = datetime.now(UTC)
    user.deletion_requested_at = now
    if linkedin.get_account(db, user.id) is not None:
        linkedin.disconnect(db, user.id)  # also cancels planned posts
    enrichment.stop_all(db, user.id)
    extension.revoke_all(db, user.id)
    db.execute(delete(AccountToken).where(AccountToken.user_id == user.id))
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    enqueue_after_commit(db, TASK, (str(user.id),))


def run(user_id: uuid.UUID) -> bool:
    """Worker: delete the account's rows. Does nothing to an account that didn't ask for it."""
    with unit_of_work() as db:
        user = db.get(User, user_id, with_for_update=True)
        if user is None or user.deletion_requested_at is None:
            return False
        db.execute(delete(User).where(User.id == user_id))
    log.info("account.deleted")
    return True


def sweep() -> int:
    """Worker, hourly: send again any deletion still waiting, and forget old links."""
    with unit_of_work() as db:
        waiting = db.scalars(select(User.id).where(User.deletion_requested_at.is_not(None))).all()
        links.prune(db)
    for user_id in waiting:
        send_task(TASK, (str(user_id),))
    return len(waiting)

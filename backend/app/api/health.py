"""`/healthz`: the process is up. `/readyz`: the database and Redis both answer (503 otherwise)."""

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.logging import get_logger
from app.core.redis import get_redis
from app.db.session import get_engine

router = APIRouter(tags=["health"])
log = get_logger(__name__)


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


def _database() -> None:
    with get_engine().connect() as conn:
        conn.execute(text("select 1"))


def _redis() -> None:
    get_redis().ping()


@router.get("/readyz")
def readyz(response: Response) -> dict[str, object]:
    failed = []
    for name, check in (("database", _database), ("redis", _redis)):
        try:
            check()
        except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
            failed.append(name)
            log.warning("readyz.unavailable", dependency=name, error_type=type(exc).__name__)
    if failed:
        response.status_code = 503
        return {"status": "unavailable", "failed": failed}
    return {"status": "ready"}

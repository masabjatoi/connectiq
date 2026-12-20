"""Record and summarize AI and search usage.

Recording uses its own short transaction, so a call is counted even when the request that made it fails later.
Cost is an estimate from prices you set in .env (per million tokens, and per search); with no price set, only the
counts are shown, never an invented cost.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import structlog
from sqlalchemy import Date, case, cast, func, insert, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_engine
from app.modules.usage.models import UsageEvent

log = structlog.get_logger()


def record(
    owner_id: uuid.UUID,
    feature: str,
    kind: str,
    provider: str,
    model: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    ok: bool = True,
) -> None:
    try:
        with get_engine().begin() as conn:
            conn.execute(
                insert(UsageEvent).values(
                    owner_id=owner_id,
                    feature=feature,
                    kind=kind,
                    provider=provider,
                    model=model,
                    input_tokens=max(int(input_tokens or 0), 0),
                    output_tokens=max(int(output_tokens or 0), 0),
                    ok=ok,
                )
            )
    except Exception as exc:  # usage must never break the feature that used the model
        log.warning("usage.record_failed", error_type=type(exc).__name__)


@dataclass
class Prices:
    input_per_mtok: float | None
    output_per_mtok: float | None
    per_search: float | None


def prices() -> Prices:
    s = get_settings()
    return Prices(s.llm_price_input_per_mtok, s.llm_price_output_per_mtok, s.search_price_per_call)


def cost(p: Prices, input_tokens: int, output_tokens: int, searches: int) -> float | None:
    parts: list[float] = []
    if input_tokens or output_tokens:
        if p.input_per_mtok is None or p.output_per_mtok is None:
            return None
        parts.append(input_tokens / 1e6 * p.input_per_mtok + output_tokens / 1e6 * p.output_per_mtok)
    if searches:
        if p.per_search is None:
            return None
        parts.append(searches * p.per_search)
    return round(sum(parts), 4)


@dataclass
class Totals:
    calls: int
    searches: int
    failed: int
    input_tokens: int
    output_tokens: int
    estimated_cost: float | None


def summary(
    db: Session, owner_id: uuid.UUID, since: date
) -> tuple[Totals, dict[str, Totals], list[dict[str, object]]]:
    """Totals, totals per feature, and per day, from `since` (inclusive)."""
    p = prices()
    start = datetime.combine(since, datetime.min.time(), UTC)
    mine = (UsageEvent.owner_id == owner_id, UsageEvent.created_at >= start)
    model = case((UsageEvent.kind == "model", 1), else_=0)
    search = case((UsageEvent.kind == "search", 1), else_=0)
    cols = (
        func.coalesce(func.sum(model), 0),
        func.coalesce(func.sum(search), 0),
        func.coalesce(func.sum(case((UsageEvent.ok.is_(False), 1), else_=0)), 0),
        func.coalesce(func.sum(UsageEvent.input_tokens), 0),
        func.coalesce(func.sum(UsageEvent.output_tokens), 0),
    )

    def totals(row: tuple[int, int, int, int, int]) -> Totals:
        calls, searches, failed, i, o = (int(v) for v in row)
        return Totals(calls, searches, failed, i, o, cost(p, i, o, searches))

    overall = totals(db.execute(select(*cols).where(*mine)).one())
    per_feature = {
        f: totals(tuple(rest))
        for f, *rest in db.execute(
            select(UsageEvent.feature, *cols).where(*mine).group_by(UsageEvent.feature)
        )
    }
    day = cast(UsageEvent.created_at, Date)
    per_day = [
        {"date": d, "calls": int(c), "searches": int(s), "tokens": int(i) + int(o)}
        for d, c, s, _f, i, o in db.execute(select(day, *cols).where(*mine).group_by(day).order_by(day))
    ]
    return overall, per_feature, per_day


def default_since(today: date, days: int = 30) -> date:
    return today - timedelta(days=days - 1)

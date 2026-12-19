"""How good is a ranking? Measured against your own judgments ("worth contacting for this objective" or not), never
against the scores themselves, and against what happened after you reached out.

Only people you judged count. Precision@K is "of the people in the top K that you judged, how many were relevant",
reported with how many you judged, so 1 judged person reads as 1 of 1, not as 100%. NDCG uses the judged people in
their ranked order (unjudged ones are skipped, not counted as misses). With fewer than a handful of judgments the
numbers say little, and the page says so.
"""

import math
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.outreach.models import Outreach, OutreachMessage
from app.modules.priorities.models import ContactScore, RankingFeedback, ScoringModel
from app.modules.priorities.service import objective, ranking

KS = (10, 20)
MIN_JUDGED = 5
POSITIVE = ("interested", "meeting_scheduled", "opportunity_identified")


@dataclass
class AtK:
    k: int
    judged: int
    relevant: int
    precision: float | None
    recall: float | None
    ndcg: float | None


@dataclass
class Metrics:
    judged: int
    relevant: int
    at: list[AtK] = field(default_factory=list)
    enough: bool = False


def _dcg(gains: list[int]) -> float:
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def metrics(ranked: list[uuid.UUID], labels: dict[uuid.UUID, bool], ks: tuple[int, ...] = KS) -> Metrics:
    """`ranked`: contact ids best first. `labels`: True = relevant, False = not relevant (judged people only)."""
    total_relevant = sum(1 for v in labels.values() if v)
    out = Metrics(judged=len(labels), relevant=total_relevant, enough=len(labels) >= MIN_JUDGED)
    for k in ks:
        top = [c for c in ranked[:k] if c in labels]
        gains = [1 if labels[c] else 0 for c in top]
        rel = sum(gains)
        ideal = sorted(gains, reverse=True)
        idcg = _dcg(ideal)
        out.at.append(
            AtK(
                k=k,
                judged=len(top),
                relevant=rel,
                precision=round(rel / len(top), 3) if top else None,
                recall=round(rel / total_relevant, 3) if total_relevant else None,
                ndcg=round(_dcg(gains) / idcg, 3) if idcg > 0 else (0.0 if top else None),
            )
        )
    return out


def judge(
    db: Session, owner_id: uuid.UUID, key: str, contact_id: uuid.UUID, label: str | None
) -> RankingFeedback | None:
    """Record (or with None, remove) your judgment, with the person's current score and model version."""
    objective(key)
    if label is None:
        db.query(RankingFeedback).filter_by(
            owner_id=owner_id, objective_key=key, contact_id=contact_id
        ).delete()
        db.commit()
        return None
    cur = db.execute(
        select(ContactScore.score, ScoringModel.version)
        .join(ScoringModel, ScoringModel.id == ContactScore.model_id)
        .where(
            ContactScore.owner_id == owner_id,
            ContactScore.contact_id == contact_id,
            ContactScore.is_current,
            ScoringModel.objective_key == key,
        )
        .order_by(ScoringModel.version.desc())
        .limit(1)
    ).first()
    if cur is None:
        from app.core.errors import not_found

        raise not_found()
    db.execute(
        insert(RankingFeedback)
        .values(
            owner_id=owner_id,
            objective_key=key,
            contact_id=contact_id,
            label=label,
            score=cur[0],
            model_version=cur[1],
        )
        .on_conflict_do_update(
            constraint="uq_ranking_feedback_owner_objective_contact",
            set_={"label": label, "score": cur[0], "model_version": cur[1], "updated_at": func.now()},
        )
    )
    db.commit()
    return db.scalars(
        select(RankingFeedback).filter_by(owner_id=owner_id, objective_key=key, contact_id=contact_id)
    ).first()


def labels_for(
    db: Session, owner_id: uuid.UUID, key: str, ids: list[uuid.UUID] | None = None
) -> dict[uuid.UUID, str]:
    q = select(RankingFeedback.contact_id, RankingFeedback.label).where(
        RankingFeedback.owner_id == owner_id, RankingFeedback.objective_key == key
    )
    if ids is not None:
        q = q.where(RankingFeedback.contact_id.in_(ids))
    return dict(db.execute(q).all())


def evaluate(db: Session, owner_id: uuid.UUID, key: str, top: int = 50) -> dict[str, Any]:
    objective(key)
    rows, total, model = ranking(db, owner_id, key, limit=max(max(KS), top))
    ranked = [c.id for _s, c, _st in rows]
    judged = {c: v == "relevant" for c, v in labels_for(db, owner_id, key).items()}
    m = metrics(ranked, judged)
    # Outcomes: of the top people you actually reached out to, how many answered, and how many led somewhere.
    top_ids = ranked[:top]
    reached = replied = positive = 0
    if top_ids:
        sent = (
            select(OutreachMessage.outreach_id)
            .where(OutreachMessage.state == "sent")
            .group_by(OutreachMessage.outreach_id)
            .subquery()
        )
        got = (
            select(OutreachMessage.outreach_id)
            .where(OutreachMessage.state == "received")
            .group_by(OutreachMessage.outreach_id)
            .subquery()
        )
        per_contact = db.execute(
            select(
                Outreach.contact_id,
                func.bool_or(sent.c.outreach_id.is_not(None)),
                func.bool_or(got.c.outreach_id.is_not(None)),
                func.bool_or(Outreach.status.in_(POSITIVE)),
            )
            .outerjoin(sent, sent.c.outreach_id == Outreach.id)
            .outerjoin(got, got.c.outreach_id == Outreach.id)
            .where(Outreach.owner_id == owner_id, Outreach.contact_id.in_(top_ids))
            .group_by(Outreach.contact_id)
        ).all()
        reached = sum(1 for _c, s, _g, _p in per_contact if s)
        replied = sum(1 for _c, s, g, _p in per_contact if s and g)
        positive = sum(1 for _c, _s, _g, p in per_contact if p)
    by_version = [
        {"version": v, "judged": int(n), "relevant": int(r)}
        for v, n, r in db.execute(
            select(
                RankingFeedback.model_version,
                func.count(),
                func.count().filter(RankingFeedback.label == "relevant"),
            )
            .where(RankingFeedback.owner_id == owner_id, RankingFeedback.objective_key == key)
            .group_by(RankingFeedback.model_version)
            .order_by(RankingFeedback.model_version)
        )
    ]
    return {
        "objective": key,
        "model_version": model.version if model else None,
        "ranked": total,
        "judged": m.judged,
        "relevant": m.relevant,
        "enough": m.enough,
        "min_judged": MIN_JUDGED,
        "at": [a.__dict__ for a in m.at],
        "outcomes": {"top": len(top_ids), "reached": reached, "replied": replied, "positive": positive},
        "by_version": by_version,
    }

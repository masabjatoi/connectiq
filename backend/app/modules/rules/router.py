"""The user's own rules and categories. Every change re-classifies all their results in the background."""

import uuid
from dataclasses import replace

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.connections import rules as builtin
from app.modules.connections.models import Connection
from app.modules.connections.ruleset import Result, UserRule
from app.modules.jobs.repository import JobRepository
from app.modules.rules import service
from app.modules.rules.schemas import (
    BuiltinCategoryRules,
    BuiltinLevelRules,
    BuiltinRulesOut,
    CategoryIn,
    Classified,
    PreviewIn,
    PreviewOut,
    RuleIn,
    RuleOut,
    UserCategoryOut,
)

router = APIRouter(prefix="/api/v1", tags=["rules"])


# --- Categories -------------------------------------------------------------------------------------------------


@router.get("/categories", response_model=list[UserCategoryOut])
def list_categories(
    user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[UserCategoryOut]:
    """Built-in categories first, then the user's own."""
    return [
        UserCategoryOut(key=k, label=label, custom=c) for k, label, c in service.user_categories(db, user.id)
    ]


@router.post("/categories", status_code=status.HTTP_201_CREATED, response_model=UserCategoryOut)
def create_category(
    body: CategoryIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> UserCategoryOut:
    category = service.create_category(db, user.id, body.label)
    return UserCategoryOut(key=category.key, label=category.label, custom=True)


@router.patch("/categories/{key}", response_model=UserCategoryOut)
def rename_category(
    key: str, body: CategoryIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> UserCategoryOut:
    category = service.rename_category(db, user.id, key, body.label)
    return UserCategoryOut(key=category.key, label=category.label, custom=True)


@router.delete("/categories/{key}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    key: str, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete_category(db, user.id, key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Rules --------------------------------------------------------------------------------------------------------


@router.get("/rules", response_model=list[RuleOut])
def list_rules(user: User = Depends(current_user), db: Session = Depends(get_session)) -> list[RuleOut]:
    return [RuleOut.model_validate(r) for r in service.list_rules(db, user.id)]


@router.post("/rules", status_code=status.HTTP_201_CREATED, response_model=RuleOut)
def create_rule(
    body: RuleIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> RuleOut:
    return RuleOut.model_validate(service.create_rule(db, user.id, body))


@router.put("/rules/{rule_id}", response_model=RuleOut)
def update_rule(
    rule_id: uuid.UUID, body: RuleIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> RuleOut:
    return RuleOut.model_validate(service.update_rule(db, user.id, rule_id, body))


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(
    rule_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Response:
    service.delete_rule(db, user.id, rule_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _classified(result: Result) -> Classified:
    return Classified(categories=list(result.categories), seniority=result.seniority)


@router.post("/rules/preview", response_model=PreviewOut)
def preview(
    body: PreviewIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> PreviewOut:
    """What a title gets from the built-in rules, from the user's rules, and with a rule being written."""
    ruleset = service.load_ruleset(db, user.id)
    builtin_only = replace(ruleset, rules=())
    current = ruleset.classify(body.position)
    with_draft = matches_title = in_job = None
    if body.draft is not None:
        service.require_known_categories(
            db, user.id, [*body.draft.add_categories, *body.draft.remove_categories]
        )
        draft = UserRule(
            id="draft",
            kind=body.draft.kind,
            match=body.draft.match,
            phrase=body.draft.phrase,
            add=tuple(body.draft.add_categories),
            remove=tuple(body.draft.remove_categories),
            level=body.draft.level,
        )
        drafted = replace(ruleset, rules=(*ruleset.rules, draft))
        with_draft = _classified(drafted.classify(body.position))
        only_draft = replace(ruleset, rules=(draft,))
        matches_title = bool(only_draft.matching(body.position))
        if body.job_id is not None:
            job = JobRepository(db, user.id).get(body.job_id)
            titles = db.execute(
                select(Connection.position, func.count())
                .where(
                    Connection.owner_id == user.id,
                    Connection.job_id == job.id,
                    Connection.position.is_not(None),
                )
                .group_by(Connection.position)
            ).all()
            in_job = sum(int(n) for title, n in titles if title is not None and only_draft.matching(title))
    return PreviewOut(
        builtin=_classified(builtin_only.classify(body.position)),
        current=_classified(current),
        matched_rule_ids=[uuid.UUID(i) for i in current.matched],
        with_draft=with_draft,
        draft_matches_title=matches_title,
        draft_matches_in_job=in_job,
    )


@router.get("/rules/builtin", response_model=BuiltinRulesOut)
def builtin_rules() -> BuiltinRulesOut:
    """The built-in rules, read-only, so users can see what their own rules extend."""
    return BuiltinRulesOut(
        version=builtin.RULES_VERSION,
        categories=[
            BuiltinCategoryRules(
                key=c.key,
                label=c.label,
                phrases=list(builtin.RULES.get(c.key, ())),
                only_at_start=list(builtin.LEADING.get(c.key, ())),
                not_when=list(builtin.EXCLUSIONS.get(c.key, ())),
            )
            for c in builtin.CATEGORIES
            if c.key in builtin.RULES
        ],
        seniority=[
            BuiltinLevelRules(
                key=level.key,
                label=level.label,
                phrases=[
                    *builtin.SENIORITY_RULES.get(level.key, ()),
                    *(f"(whole title) {p}" for p in builtin.SENIORITY_EXACT.get(level.key, ())),
                ],
                not_when=list(builtin.SENIORITY_EXCLUSIONS.get(level.key, ())),
            )
            for level in builtin.SENIORITY_LEVELS
            if level.key not in ("mid", "unknown")
        ],
        abbreviations=dict(builtin.ABBREVIATIONS),
    )

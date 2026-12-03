"""The user's own rules and categories, and the ruleset built from them.

Every change raises the user's `rules_revision` and queues a re-classification of all their results after the
transaction commits (reclassify.py), so a rule always applies to every file, past and future.
"""

import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError, not_found
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.tasks import enqueue_after_commit, send_task
from app.db.base import uuid7
from app.modules.auth.models import User
from app.modules.connections.models import CategoryOverride, Connection
from app.modules.connections.rules import CATEGORIES, CATEGORY_KEYS
from app.modules.connections.ruleset import Ruleset, UserRule, normalize_phrase
from app.modules.rules.models import ClassificationRule, CustomCategory
from app.modules.rules.schemas import RuleIn

log = get_logger(__name__)
MAX_RULES = 500
MAX_CUSTOM_CATEGORIES = 30
RECLASSIFY_TASK = "rules.reclassify"


# --- Reading --------------------------------------------------------------------------------------------------


def custom_categories(session: Session, owner_id: uuid.UUID) -> list[CustomCategory]:
    return list(
        session.scalars(
            select(CustomCategory)
            .where(CustomCategory.owner_id == owner_id)
            .order_by(CustomCategory.created_at, CustomCategory.id)
        )
    )


def user_categories(session: Session, owner_id: uuid.UUID) -> list[tuple[str, str, bool]]:
    """(key, label, custom) for every category this user can use: built-in first, then their own."""
    own = [(c.key, c.label, True) for c in custom_categories(session, owner_id)]
    return [(c.key, c.label, False) for c in CATEGORIES] + own


def category_labels(session: Session, owner_id: uuid.UUID) -> dict[str, str]:
    return {key: label for key, label, _ in user_categories(session, owner_id)}


def revision(session: Session, owner_id: uuid.UUID) -> int:
    return int(session.scalar(select(User.rules_revision).where(User.id == owner_id)) or 0)


def load_ruleset(session: Session, owner_id: uuid.UUID) -> Ruleset:
    rules = session.scalars(
        select(ClassificationRule)
        .where(ClassificationRule.owner_id == owner_id)
        .order_by(ClassificationRule.created_at, ClassificationRule.id)
    )
    return Ruleset(
        rules=tuple(
            UserRule(
                id=str(r.id),
                kind=r.kind,  # type: ignore[arg-type]
                match=r.match,  # type: ignore[arg-type]
                phrase=r.phrase,
                add=tuple(r.add_categories),
                remove=tuple(r.remove_categories),
                level=r.level,
            )
            for r in rules
        ),
        custom_categories=tuple(c.key for c in custom_categories(session, owner_id)),
        revision=revision(session, owner_id),
    )


def list_rules(session: Session, owner_id: uuid.UUID) -> list[ClassificationRule]:
    return list(
        session.scalars(
            select(ClassificationRule)
            .where(ClassificationRule.owner_id == owner_id)
            .order_by(ClassificationRule.created_at.desc(), ClassificationRule.id.desc())
        )
    )


# --- Changing -------------------------------------------------------------------------------------------------


def rules_changed(session: Session, owner_id: uuid.UUID) -> None:
    """Raise the revision and re-classify everything once this transaction has committed."""
    session.execute(update(User).where(User.id == owner_id).values(rules_revision=User.rules_revision + 1))
    enqueue_after_commit(session, RECLASSIFY_TASK, (str(owner_id),))


def request_reclassify(owner_id: uuid.UUID, version: str) -> None:
    """Queue a re-classification because results are older than the ruleset. At most once a minute per version."""
    try:
        if not get_redis().set(f"reclassify:requested:{owner_id}:{version}", "1", nx=True, ex=60):
            return
    except Exception as exc:  # noqa: BLE001 - without Redis the task can't be queued anyway; the next view retries
        log.warning("rules.reclassify_request_failed", error_type=type(exc).__name__)
        return
    send_task(RECLASSIFY_TASK, (str(owner_id),))


def require_known_categories(session: Session, owner_id: uuid.UUID, keys: list[str]) -> None:
    known = set(CATEGORY_KEYS) | {c.key for c in custom_categories(session, owner_id)}
    if any(k not in known for k in keys):
        raise UnprocessableError(
            "categories.unknown", "One of these categories doesn't exist. Refresh and try again."
        )


def _rule(session: Session, owner_id: uuid.UUID, rule_id: uuid.UUID) -> ClassificationRule:
    found = session.scalars(
        select(ClassificationRule).where(
            ClassificationRule.owner_id == owner_id, ClassificationRule.id == rule_id
        )
    ).first()
    if found is None:
        raise not_found()
    return found


def _apply(session: Session, owner_id: uuid.UUID, rule: ClassificationRule, data: RuleIn) -> None:
    require_known_categories(session, owner_id, [*data.add_categories, *data.remove_categories])
    key = normalize_phrase(data.phrase)
    clash = session.scalars(
        select(ClassificationRule.id).where(
            ClassificationRule.owner_id == owner_id,
            ClassificationRule.kind == data.kind,
            ClassificationRule.match == data.match,
            ClassificationRule.phrase_key == key,
            ClassificationRule.id != rule.id,
        )
    ).first()
    if clash is not None:
        raise ConflictError(
            "rules.duplicate", "You already have a rule like this for that phrase. Edit that one instead."
        )
    rule.kind, rule.match, rule.phrase, rule.phrase_key = data.kind, data.match, data.phrase, key
    rule.add_categories, rule.remove_categories, rule.level = (
        data.add_categories,
        data.remove_categories,
        data.level,
    )


def create_rule(session: Session, owner_id: uuid.UUID, data: RuleIn) -> ClassificationRule:
    count = session.scalar(select(func.count()).where(ClassificationRule.owner_id == owner_id)) or 0
    if count >= MAX_RULES:
        raise ConflictError("rules.too_many", f"You can have up to {MAX_RULES} rules. Delete some first.")
    # Time-ordered id (lists sort by creation), set now because the duplicate check compares it.
    rule = ClassificationRule(id=uuid7(), owner_id=owner_id)
    _apply(session, owner_id, rule, data)
    session.add(rule)
    session.flush()  # assigns the id
    rules_changed(session, owner_id)
    return rule


def update_rule(
    session: Session, owner_id: uuid.UUID, rule_id: uuid.UUID, data: RuleIn
) -> ClassificationRule:
    rule = _rule(session, owner_id, rule_id)
    _apply(session, owner_id, rule, data)
    session.flush()
    rules_changed(session, owner_id)
    return rule


def delete_rule(session: Session, owner_id: uuid.UUID, rule_id: uuid.UUID) -> None:
    session.delete(_rule(session, owner_id, rule_id))
    rules_changed(session, owner_id)


def _label_key(label: str) -> str:
    return " ".join(label.split()).lower()


def _require_free_label(
    session: Session, owner_id: uuid.UUID, label: str, except_id: uuid.UUID | None
) -> None:
    builtin = {c.label.lower() for c in CATEGORIES}
    stmt = select(CustomCategory.id).where(
        CustomCategory.owner_id == owner_id, CustomCategory.label_key == _label_key(label)
    )
    if except_id is not None:
        stmt = stmt.where(CustomCategory.id != except_id)
    if session.scalars(stmt).first() is not None or _label_key(label) in builtin:
        raise ConflictError("categories.duplicate", "A category with this name already exists.")


def create_category(session: Session, owner_id: uuid.UUID, label: str) -> CustomCategory:
    count = session.scalar(select(func.count()).where(CustomCategory.owner_id == owner_id)) or 0
    if count >= MAX_CUSTOM_CATEGORIES:
        raise ConflictError(
            "categories.too_many", f"You can have up to {MAX_CUSTOM_CATEGORIES} categories of your own."
        )
    _require_free_label(session, owner_id, label, None)
    category = CustomCategory(
        id=uuid.uuid4(),
        owner_id=owner_id,
        key="c_" + uuid.uuid4().hex[:10],
        label=label,
        label_key=_label_key(label),
    )
    session.add(category)
    session.flush()
    rules_changed(session, owner_id)  # a new category changes the category list everywhere
    return category


def _custom(session: Session, owner_id: uuid.UUID, key: str) -> CustomCategory:
    found = session.scalars(
        select(CustomCategory).where(CustomCategory.owner_id == owner_id, CustomCategory.key == key)
    ).first()
    if found is None:
        raise not_found()
    return found


def rename_category(session: Session, owner_id: uuid.UUID, key: str, label: str) -> CustomCategory:
    category = _custom(session, owner_id, key)
    _require_free_label(session, owner_id, label, category.id)
    category.label, category.label_key = label, _label_key(label)
    return category  # labels aren't stored on results: nothing to re-classify


def delete_category(session: Session, owner_id: uuid.UUID, key: str) -> None:
    """Delete one of the user's categories and take it out of their rules, fixes and results."""
    category = _custom(session, owner_id, key)
    session.execute(
        update(ClassificationRule)
        .where(ClassificationRule.owner_id == owner_id)
        .values(
            add_categories=func.array_remove(ClassificationRule.add_categories, key),
            remove_categories=func.array_remove(ClassificationRule.remove_categories, key),
        )
    )
    session.execute(
        delete(ClassificationRule).where(
            ClassificationRule.owner_id == owner_id,
            ClassificationRule.kind == "category",
            func.cardinality(ClassificationRule.add_categories) == 0,
            func.cardinality(ClassificationRule.remove_categories) == 0,
        )
    )
    session.execute(
        update(CategoryOverride)
        .where(CategoryOverride.owner_id == owner_id)
        .values(categories=func.array_remove(CategoryOverride.categories, key))
    )
    session.execute(
        delete(CategoryOverride).where(
            CategoryOverride.owner_id == owner_id, func.cardinality(CategoryOverride.categories) == 0
        )
    )
    session.execute(
        update(Connection)
        .where(Connection.owner_id == owner_id, Connection.categories_overridden)
        .values(categories=func.array_remove(Connection.categories, key))
    )
    # A fixed person whose only category was this one goes back to the rules' answer.
    session.execute(
        update(Connection)
        .where(
            Connection.owner_id == owner_id,
            Connection.categories_overridden,
            func.cardinality(Connection.categories) == 0,
        )
        .values(categories_overridden=False)
    )
    session.delete(category)
    rules_changed(session, owner_id)

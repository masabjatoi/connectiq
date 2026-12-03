"""A user's complete classification ruleset: the built-in rules (rules.py) extended by the user's own rules.

Pure: no database here. The same function classifies a title during processing, when rules change and every
existing result is re-classified, and in the "try a title" preview, so the three always agree.

Precedence (highest first): a fix for one person (overrides.py) > the user's rules > the built-in rules.
- A category rule adds and/or removes categories. When rules disagree, removing wins.
- A seniority rule sets the level; when several match, the highest level wins.
- Match types: "contains" = the phrase as whole words in a current role of the title (past roles and the
  company after " at " / "@" are ignored, as for the built-in rules); "exact" = the whole title, ignoring case,
  spacing, punctuation and common abbreviations ("Sr." = "Senior").
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from app.modules.connections.rules import (
    CATEGORY_KEYS,
    RULES_VERSION,
    SENIORITY_KEYS,
    classify,
    normalize_title,
    segments,
    seniority,
)

RuleKind = Literal["category", "seniority"]
MatchType = Literal["contains", "exact"]
RULE_KINDS: tuple[RuleKind, ...] = ("category", "seniority")
MATCH_TYPES: tuple[MatchType, ...] = ("contains", "exact")
# Categories a rule may never add or remove: they describe the absence of a match, not a group.
NOT_RULE_TARGETS = frozenset({"other", "unknown"})
_CUSTOM_KEY = re.compile(r"^c_[0-9a-f]{10}$")


def is_category_key(key: str) -> bool:
    """Shaped like a category key: a built-in one, or one of the form users' own categories get."""
    return key in CATEGORY_KEYS or bool(_CUSTOM_KEY.match(key))


def normalize_phrase(phrase: str) -> str:
    """The form a phrase or a whole title is compared in ("Sr. HR-Manager" -> "senior hr manager")."""
    return normalize_title(phrase).strip()


@dataclass(frozen=True)
class UserRule:
    id: str
    kind: RuleKind
    match: MatchType
    phrase: str
    add: tuple[str, ...] = ()
    remove: tuple[str, ...] = ()
    level: str | None = None

    @property
    def key(self) -> str:
        return normalize_phrase(self.phrase)


@dataclass(frozen=True)
class Result:
    categories: tuple[str, ...]
    seniority: str
    matched: tuple[str, ...] = ()  # ids of the user's rules that matched


@dataclass(frozen=True)
class Ruleset:
    rules: tuple[UserRule, ...] = ()
    custom_categories: tuple[str, ...] = ()  # keys of the user's own categories, in creation order
    revision: int = 0
    _order: dict[str, int] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        order = {k: i for i, k in enumerate((*CATEGORY_KEYS, *self.custom_categories))}
        object.__setattr__(self, "_order", order)

    @property
    def version(self) -> str:
        """Recorded on each job: results classified with an older version are re-classified."""
        return ruleset_version(self.revision)

    @property
    def category_keys(self) -> tuple[str, ...]:
        return (*CATEGORY_KEYS, *self.custom_categories)

    def _matches(self, rule: UserRule, roles: list[str], whole: str) -> bool:
        key = rule.key
        if not key:
            return False
        if rule.match == "exact":
            return whole == key
        return any(f" {key} " in role for role in roles)

    def matching(self, position: str | None) -> list[UserRule]:
        if not position or not position.strip():
            return []
        roles, whole = segments(position), normalize_phrase(position)
        return [r for r in self.rules if self._matches(r, roles, whole)]

    def classify(self, position: str | None) -> Result:
        if not position or not position.strip():
            return Result(("unknown",), "unknown")
        found = set(classify(position).categories) - NOT_RULE_TARGETS
        matched = self.matching(position)
        for rule in matched:
            if rule.kind == "category":
                found.update(rule.add)
        for rule in matched:
            if rule.kind == "category":
                found.difference_update(rule.remove)
        known = [k for k in found if k in self._order]
        categories = tuple(sorted(known, key=self._order.__getitem__)) or ("other",)

        level = seniority(position, categories)
        own_levels = [r.level for r in matched if r.kind == "seniority" and r.level in SENIORITY_KEYS]
        if own_levels:
            level = min(own_levels, key=SENIORITY_KEYS.index)  # SENIORITY_KEYS is highest first
        return Result(categories, level, tuple(r.id for r in matched))


BUILTIN = Ruleset()


def ruleset_version(revision: int) -> str:
    return f"{RULES_VERSION}/{revision}"

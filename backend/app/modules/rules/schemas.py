import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.connections.rules import SENIORITY_KEYS
from app.modules.connections.ruleset import NOT_RULE_TARGETS, normalize_phrase

MAX_TARGETS = 10


class RuleIn(BaseModel):
    kind: Literal["category", "seniority"]
    match: Literal["contains", "exact"] = "contains"
    phrase: str = Field(min_length=1, max_length=100)
    add_categories: list[str] = Field(default_factory=list, max_length=MAX_TARGETS)
    remove_categories: list[str] = Field(default_factory=list, max_length=MAX_TARGETS)
    level: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "RuleIn":
        self.phrase = " ".join(self.phrase.split())
        if not normalize_phrase(self.phrase):
            raise ValueError("The phrase needs at least one letter or digit.")
        self.add_categories = list(dict.fromkeys(self.add_categories))
        self.remove_categories = list(dict.fromkeys(self.remove_categories))
        if self.kind == "category":
            if self.level is not None:
                raise ValueError("A category rule can't set a seniority level.")
            if not self.add_categories and not self.remove_categories:
                raise ValueError("Choose at least one category to add or remove.")
            if set(self.add_categories) & set(self.remove_categories):
                raise ValueError("A category can't be both added and removed by the same rule.")
            if (set(self.add_categories) | set(self.remove_categories)) & NOT_RULE_TARGETS:
                raise ValueError("'Other' and 'Unknown' are set automatically and can't be used in a rule.")
        else:
            if self.add_categories or self.remove_categories:
                raise ValueError("A seniority rule can't change categories.")
            if self.level not in SENIORITY_KEYS or self.level == "unknown":
                raise ValueError("Choose a seniority level.")
        return self


class RuleOut(BaseModel):
    id: uuid.UUID
    kind: str
    match: str
    phrase: str
    add_categories: list[str]
    remove_categories: list[str]
    level: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class CategoryIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def _clean(self) -> "CategoryIn":
        self.label = " ".join(self.label.split())
        if not self.label:
            raise ValueError("Give the category a name.")
        return self


class UserCategoryOut(BaseModel):
    key: str
    label: str
    custom: bool


class Classified(BaseModel):
    categories: list[str]
    seniority: str


class PreviewIn(BaseModel):
    position: str = Field(min_length=1, max_length=300)
    draft: RuleIn | None = None  # a rule being written: how it would change this title
    job_id: uuid.UUID | None = None  # with a draft: how many of this job's connections it would match


class PreviewOut(BaseModel):
    builtin: Classified  # the built-in rules alone
    current: Classified  # with the user's saved rules
    matched_rule_ids: list[uuid.UUID]
    with_draft: Classified | None
    draft_matches_title: bool | None
    draft_matches_in_job: int | None


class BuiltinCategoryRules(BaseModel):
    key: str
    label: str
    phrases: list[str]
    only_at_start: list[str]
    not_when: list[str]


class BuiltinLevelRules(BaseModel):
    key: str
    label: str
    phrases: list[str]
    not_when: list[str]


class BuiltinRulesOut(BaseModel):
    version: str
    categories: list[BuiltinCategoryRules]
    seniority: list[BuiltinLevelRules]
    abbreviations: dict[str, str]

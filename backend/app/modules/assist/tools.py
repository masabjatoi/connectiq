"""The only things the model can do: read the user's results for one job, through existing queries.

Every tool is read-only and scoped to the owner and the job. Emails are never returned, so they never reach the model.
The model writes tool arguments as JSON; they are validated here, and a bad argument becomes an error message the
model can read and correct, never an exception.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.pagination import PageParams, Sort
from app.modules.connections import insights
from app.modules.connections.filters import ConnectionFilters
from app.modules.connections.models import Connection
from app.modules.connections.repository import ConnectionRepository
from app.modules.connections.rules import SENIORITY_KEYS, SENIORITY_LABELS
from app.modules.jobs.models import ProcessingJob

MAX_COMPANIES = 10


@dataclass
class Context:
    session: Session
    owner_id: uuid.UUID
    job: ProcessingJob
    labels: dict[str, str]  # category key -> label, built-in and the user's own
    people: dict[str, dict[str, Any]] = field(
        default_factory=dict
    )  # every person shown, by id, for the screen


def person_brief(c: Connection, labels: dict[str, str]) -> dict[str, Any]:
    """What the model (and the screen) may see of a person. No email, on purpose."""
    return {
        "id": str(c.id),
        "name": c.full_name,
        "position": c.position,
        "company": c.company,
        "categories": [labels.get(k, k) for k in c.categories],
        "seniority": SENIORITY_LABELS.get(c.seniority, c.seniority),
        "connected_on": c.connected_on.isoformat() if c.connected_on else None,
        "profile_url": c.profile_url,
    }


class SearchArgs(BaseModel):
    categories: list[str] = Field(default_factory=list, max_length=20)
    seniority: list[str] = Field(default_factory=list, max_length=6)
    text: str | None = Field(default=None, max_length=100)
    company: str | None = Field(default=None, max_length=100)
    connected_from: date | None = None
    connected_to: date | None = None
    sort: Literal["name", "company", "connected_on"] | None = None
    order: Literal["asc", "desc"] = "asc"
    limit: int = Field(default=10, ge=1)

    @field_validator("seniority")
    @classmethod
    def _levels(cls, value: list[str]) -> list[str]:
        if any(v not in SENIORITY_KEYS for v in value):
            raise ValueError(f"seniority must be among {', '.join(SENIORITY_KEYS)}")
        return value


class PersonArgs(BaseModel):
    id: uuid.UUID


class CompanyArgs(BaseModel):
    categories: list[str] = Field(default_factory=list, max_length=20)
    text: str | None = Field(default=None, max_length=100)
    limit: int = Field(default=10, ge=1)


def definitions(labels: dict[str, str]) -> list[dict[str, Any]]:
    """The tools as the model sees them (OpenAI function-calling format)."""
    categories = {"type": "array", "items": {"type": "string", "enum": list(labels)}}
    category_help = "; ".join(f"{k} = {v}" for k, v in labels.items())
    levels = "; ".join(f"{k} = {SENIORITY_LABELS[k]}" for k in SENIORITY_KEYS)
    max_rows = get_settings().assist_max_rows

    def fn(
        name: str, description: str, properties: dict[str, Any], required: list[str] | None = None
    ) -> dict[str, Any]:
        params = {"type": "object", "properties": properties, "required": required or []}
        return {
            "type": "function",
            "function": {"name": name, "description": description, "parameters": params},
        }

    return [
        fn(
            "search_connections",
            "Find connections in this file. All filters combine (AND); several categories or levels match any of "
            f"them. Returns the total and up to {max_rows} people. Categories: {category_help}. Levels: {levels}.",
            {
                "categories": categories,
                "seniority": {"type": "array", "items": {"type": "string", "enum": list(SENIORITY_KEYS)}},
                "text": {"type": "string", "description": "Words in the name, title or company"},
                "company": {"type": "string", "description": "Company name contains"},
                "connected_from": {"type": "string", "description": "YYYY-MM-DD"},
                "connected_to": {"type": "string", "description": "YYYY-MM-DD"},
                "sort": {"type": "string", "enum": ["name", "company", "connected_on"]},
                "order": {"type": "string", "enum": ["asc", "desc"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": max_rows},
            },
        ),
        fn(
            "get_person",
            "Everything saved about one person, by the id from search_connections.",
            {"id": {"type": "string"}},
            ["id"],
        ),
        fn("overview", "How many connections the file has, per category and per seniority level.", {}),
        fn(
            "top_companies",
            f"Companies with the most connections, optionally only counting some categories. Up to {MAX_COMPANIES}.",
            {
                "categories": categories,
                "text": {"type": "string"},
                "limit": {"type": "integer", "maximum": MAX_COMPANIES},
            },
        ),
    ]


def _search(ctx: Context, args: SearchArgs) -> dict[str, Any]:
    known = [c for c in args.categories if c in ctx.labels]
    filters = ConnectionFilters(
        categories=known,
        seniority=args.seniority,
        q=args.text,
        company=args.company,
        connected_from=args.connected_from,
        connected_to=args.connected_to,
    )
    limit = min(args.limit, get_settings().assist_max_rows)
    rows, total = ConnectionRepository(ctx.session, ctx.owner_id).page(
        ctx.job.id, filters, PageParams(1, limit), Sort(args.sort, args.order)
    )
    people = [person_brief(r, ctx.labels) for r in rows]
    for p in people:
        ctx.people[p["id"]] = p
    return {"total": total, "shown": len(people), "people": people}


def _person(ctx: Context, args: PersonArgs) -> dict[str, Any]:
    found = ctx.session.scalars(
        select(Connection).where(
            Connection.owner_id == ctx.owner_id, Connection.job_id == ctx.job.id, Connection.id == args.id
        )
    ).first()
    if found is None:
        return {"error": "No person with that id in this file."}
    brief = person_brief(found, ctx.labels)
    ctx.people[brief["id"]] = brief
    return {**brief, "categories_fixed_by_user": found.categories_overridden}


def _overview(ctx: Context) -> dict[str, Any]:
    stats = insights.stats(ctx.session, ctx.owner_id, ctx.job.id)
    counts = (ctx.job.summary or {}).get("categories", {})
    return {
        "connections": ctx.job.valid_rows,
        "by_category": {ctx.labels.get(k, k): n for k, n in counts.items() if n},
        "by_seniority": {SENIORITY_LABELS[k]: n for k, n in stats.by_seniority.items() if n},
        "first_connected": stats.by_month[0][0] if stats.by_month else None,
        "last_connected": stats.by_month[-1][0] if stats.by_month else None,
    }


def _companies(ctx: Context, args: CompanyArgs) -> dict[str, Any]:
    known = [c for c in args.categories if c in ctx.labels]
    rows, total = insights.companies(
        ctx.session,
        ctx.owner_id,
        ctx.job.id,
        categories=known,
        q=args.text,
        sort="size",
        params=PageParams(1, min(args.limit, MAX_COMPANIES)),
    )
    return {
        "companies_in_total": total,
        "companies": [
            {
                "name": r.name,
                "people": r.count,
                "by_category": {ctx.labels.get(k, k): n for k, n in r.categories.items()},
            }
            for r in rows
        ],
    }


@dataclass(frozen=True)
class Step:
    tool: str
    arguments: dict[str, Any]
    summary: str


def _summary(name: str, args: BaseModel | None, result: dict[str, Any], labels: dict[str, str]) -> str:
    if "error" in result:
        return f"{name}: {result['error']}"
    if isinstance(args, SearchArgs):
        parts = [", ".join(labels.get(c, c) for c in args.categories if c in labels)]
        parts.append(", ".join(SENIORITY_LABELS[s] for s in args.seniority))
        parts += [
            f'"{args.text}"' if args.text else "",
            f"company contains {args.company}" if args.company else "",
        ]
        if args.connected_from or args.connected_to:
            parts.append(f"connected {args.connected_from or '...'} to {args.connected_to or '...'}")
        criteria = "; ".join(p for p in parts if p) or "everyone"
        return f"Searched {criteria}: {result['total']} found"
    if isinstance(args, PersonArgs):
        return f"Looked up {result.get('name') or 'a person'}"
    if isinstance(args, CompanyArgs):
        return f"Top companies: {len(result['companies'])} of {result['companies_in_total']}"
    return "Read the overview counts"


def run(ctx: Context, name: str, raw_arguments: str) -> tuple[dict[str, Any], Step]:
    """Run one tool call. Never raises for bad input: the model gets an error it can act on."""
    try:
        data = json.loads(raw_arguments or "{}")
        if not isinstance(data, dict):
            raise ValueError("arguments must be a JSON object")
    except ValueError:
        result: dict[str, Any] = {"error": "Arguments must be a JSON object."}
        return result, Step(name, {}, f"{name}: unreadable arguments")
    args: BaseModel | None = None
    try:
        if name == "search_connections":
            args = SearchArgs.model_validate(data)
            result = _search(ctx, args)
        elif name == "get_person":
            args = PersonArgs.model_validate(data)
            result = _person(ctx, args)
        elif name == "overview":
            result = _overview(ctx)
        elif name == "top_companies":
            args = CompanyArgs.model_validate(data)
            result = _companies(ctx, args)
        else:
            result = {"error": f"There is no tool called {name}."}
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        result = {"error": f"Invalid argument {where}: {first.get('msg')}"}
    shown = args.model_dump(mode="json", exclude_defaults=True) if args is not None else {}
    return result, Step(name, shown, _summary(name, args, result, ctx.labels))

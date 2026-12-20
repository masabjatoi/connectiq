"""The only things the model can do: read the user's results for one job, and their activity, through existing queries.

Every tool is read-only and scoped to the owner and the job. Emails are never returned, so they never reach the model.
The model writes tool arguments as JSON; they are validated here, and a bad argument becomes an error message the
model can read and correct, never an exception.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import countries
from app.core.pagination import PageParams, Sort
from app.modules.activity import service as activity
from app.modules.connections import insights
from app.modules.connections.filters import ConnectionFilters
from app.modules.connections.models import Connection
from app.modules.connections.repository import ConnectionRepository
from app.modules.connections.rules import SENIORITY_KEYS, SENIORITY_LABELS
from app.modules.content import models as content_models
from app.modules.content import service as content
from app.modules.content.models import ContentPost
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
    today: date | None = None  # the user's local date when the client sends it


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
    country: str | None = Field(default=None, max_length=80)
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


class ActivityArgs(BaseModel):
    period: Literal["today", "this_week", "last_7_days", "this_month", "last_30_days"] = "this_week"


Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAYS: tuple[str, ...] = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class PostsArgs(BaseModel):
    which: Literal["next", "this_week", "next_week", "day", "search", "recently_published", "ideas"] = "next"
    weekday: Weekday | None = None  # with "day": that day of this week (Monday to Sunday)
    on_date: date | None = Field(default=None, alias="date")  # with "day": an exact date
    text: str | None = Field(default=None, max_length=100)  # with "search"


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
                "country": {
                    "type": "string",
                    "description": "Where the person is: a country name or code (Pakistan, PK). Matches the "
                    "person's country only, not words in a title or company. Use it for 'people in/from X'.",
                },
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
            "my_activity",
            "What the user did and has to do, from ConnectIQ's records: who they emailed or messaged in the period "
            "and whether they replied, job applications (in the period and all of them), where they are waiting "
            "for a response, overdue follow-ups, work completed in the period, and next steps. Names, titles, "
            "companies, dates and statuses only; no message text.",
            {
                "period": {
                    "type": "string",
                    "enum": ["today", "this_week", "last_7_days", "this_month", "last_30_days"],
                }
            },
        ),
        fn(
            "linkedin_posts",
            "The user's own LinkedIn posts saved in ConnectIQ's Content Studio, with their full text: the next "
            "planned post, this or next week's posts (Monday to Sunday), the post for one day (a weekday of this "
            "week, or an exact date), a search in titles and text, recently published ones, or ideas not yet "
            "planned. Answer from what this returns and quote the saved text; never write a different post and "
            "present it as the saved one. You can suggest improvements in your answer, but you cannot save them: "
            "the user keeps a version with Improve in Content Studio. Publishing on LinkedIn is always done by "
            "the user.",
            {
                "which": {
                    "type": "string",
                    "enum": [
                        "next",
                        "this_week",
                        "next_week",
                        "day",
                        "search",
                        "recently_published",
                        "ideas",
                    ],
                },
                "weekday": {"type": "string", "enum": list(WEEKDAYS)},
                "date": {"type": "string", "description": "YYYY-MM-DD, with which=day"},
                "text": {"type": "string", "description": "Words to find, with which=search"},
            },
        ),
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
    country = countries.normalize(args.country) if args.country else None
    if args.country and country is None:
        # Never widen a country the user asked for into a text search.
        return {"error": f"'{args.country}' isn't a country. Ask the user which country they mean."}
    filters = ConnectionFilters(
        categories=known,
        seniority=args.seniority,
        q=args.text,
        company=args.company,
        connected_from=args.connected_from,
        connected_to=args.connected_to,
        country=[country] if country else [],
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


def _post(p: ContentPost, today: date) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "title": p.title,
        "status": content_models.STATUS_LABELS[p.status],
        "category": content_models.CATEGORY_LABELS.get(p.category) if p.category else None,
        "planned_for": p.planned_for.isoformat() if p.planned_for else None,
        "weekday": p.planned_for.strftime("%A") if p.planned_for else None,
        "published_on": p.published_at.date().isoformat() if p.published_at else None,
        "overdue": bool(p.planned_for and p.planned_for < today and p.status in content_models.OPEN),
        "text": (p.body or "")[: content_models.LINKEDIN_LIMIT + 200] or None,
        "notes": (p.notes or "")[:500] or None,
        "version": p.revision,
    }


def _posts(ctx: Context, args: PostsArgs) -> dict[str, Any]:
    return posts_summary(ctx.session, ctx.owner_id, ctx.today or datetime.now(UTC).date(), args)


def posts_summary(db: Session, owner: uuid.UUID, today: date, args: PostsArgs) -> dict[str, Any]:
    """The user's saved posts, as stored. Read-only. Shared with the ConnectIQ MCP connector."""
    start, end = content.week_of(today)
    if args.which == "next":
        nxt = content.next_post(db, owner, today)
        overdue = content.overview(db, owner, today).overdue
        return {
            "today": today.isoformat(),
            "next_post": _post(nxt, today) if nxt else None,
            "overdue_not_posted": [_post(p, today) for p in overdue[:5]],
        }
    if args.which in ("this_week", "next_week"):
        if args.which == "next_week":
            start, end = start + timedelta(days=7), end + timedelta(days=7)
        posts = content.in_range(db, owner, start, end)
        return {"from": start.isoformat(), "to": end.isoformat(), "posts": [_post(p, today) for p in posts]}
    if args.which == "day":
        if args.on_date:
            day = args.on_date
        elif args.weekday:
            day = start + timedelta(days=WEEKDAYS.index(args.weekday))
        else:
            return {"error": "Say which day: a weekday or a date."}
        posts = content.in_range(db, owner, day, day)
        return {
            "day": day.isoformat(),
            "weekday": day.strftime("%A"),
            "posts": [_post(p, today) for p in posts],
        }
    if args.which == "search":
        if not args.text or len(args.text.strip()) < 2:
            return {"error": "Give at least two letters to search for."}
        f = content.PostFilters(q=args.text.strip())
    elif args.which == "recently_published":
        f = content.PostFilters(statuses=("published",))
    else:
        f = content.PostFilters(statuses=("idea", "draft"), unscheduled=True)
    posts, total = content.list_posts(db, owner, f, 1, 5)
    return {"total": total, "shown": len(posts), "posts": [_post(p, today) for p in posts]}


def _activity(ctx: Context, args: ActivityArgs) -> dict[str, Any]:
    return activity_summary(ctx.session, ctx.owner_id, ctx.today or datetime.now(UTC).date(), args)


def activity_summary(db: Session, owner: uuid.UUID, today: date, args: ActivityArgs) -> dict[str, Any]:
    """The same report the Activity page shows, cut to what answers the question. No bodies or notes.
    Shared with the ConnectIQ MCP connector."""
    r = activity.report(db, owner, today, args.period)

    def item(i: activity.WorkItem) -> dict[str, Any]:
        return {
            "what": i.title,
            "type": i.kind_label,
            "status": i.detail_status,
            "date": i.date.isoformat() if i.date else None,
            "date_is": i.date_label,
            "person": i.contact_name,
            "company": i.company_name,
        }

    return {
        "today": today.isoformat(),
        "period": f"{r.since.isoformat()} to {r.until.isoformat()}",
        "emailed_or_messaged": [
            {
                "name": c.name,
                "company": c.company,
                "channel": c.channel,
                "date": c.at.date().isoformat(),
                "purpose": c.purpose,
                "replied": c.replied,
            }
            for c in r.contacted[:40]
        ],
        "replies_received": r.replies,
        "applied_in_period": [
            {"job": a.title, "company": a.company, "applied_on": a.applied_on, "status": a.status_label}
            for a in r.applied_in_period
        ],
        "all_applications": [
            {"job": a.title, "company": a.company, "applied_on": a.applied_on, "status": a.status_label}
            for a in r.applied_all[:40]
        ],
        "all_applications_total": len(r.applied_all),
        "waiting_for_response": [item(i) for i in r.waiting[:25]],
        "overdue": [item(i) for i in r.overdue[:25]],
        "completed_in_period": [
            {"what": e.title, "type": e.kind_label, "date": e.at.date().isoformat()} for e in r.completed[:40]
        ],
        "next_steps": [item(i) for i in r.next_steps],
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
    if isinstance(args, ActivityArgs):
        return f"Read your activity ({activity.PERIOD_LABELS.get(args.period, args.period)})"
    if isinstance(args, CompanyArgs):
        return f"Top companies: {len(result['companies'])} of {result['companies_in_total']}"
    if isinstance(args, PostsArgs):
        return f"Read your LinkedIn posts ({args.which.replace('_', ' ')})"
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
        elif name == "my_activity":
            args = ActivityArgs.model_validate(data)
            result = _activity(ctx, args)
        elif name == "linkedin_posts":
            args = PostsArgs.model_validate(data)
            result = _posts(ctx, args)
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

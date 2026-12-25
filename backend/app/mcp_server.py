"""ConnectIQ as an MCP connector: read-only tools over one user's CRM, for Claude and other MCP clients.

Run it over stdio inside the api container:

    docker compose exec -T api python -m app.mcp_server

Every tool reads through the same queries the app uses, inside a READ ONLY transaction, scoped to the one user
named by MCP_OWNER_EMAIL. Nothing here writes, sends or contacts anyone. Emails are never returned, the same rule
as the in-app assistant. A bad argument comes back as {"error": ...} the caller can act on, never an exception.
"""

import logging
import sys
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.models  # noqa: F401  (registers every model)
from app.config import get_settings
from app.core import countries
from app.core.pagination import PageParams, Sort
from app.db.session import new_session
from app.modules.assist import tools as assist_tools
from app.modules.auth.models import User
from app.modules.connections.rules import SENIORITY_KEYS, SENIORITY_LABELS
from app.modules.contacts import service as contacts
from app.modules.contacts.models import Company, Contact
from app.modules.contacts.schemas import ContactRow
from app.modules.enrichment.geo import standard_city
from app.modules.outreach.models import STATUS_LABELS as OUTREACH_LABELS
from app.modules.outreach.models import Outreach
from app.modules.priorities import service as priorities
from app.modules.priorities.objectives import BY_KEY, OBJECTIVES
from app.modules.rules.service import category_labels

INSTRUCTIONS = (
    "ConnectIQ is the user's own LinkedIn CRM: their connections with resolved country, city, company and industry, "
    "daily priority rankings, outreach and follow-ups, job applications and LinkedIn posts. Prefer these tools "
    "over browsing LinkedIn for anything about the user's network. Everything is read-only. A country or city "
    "is where the person lives; it is never taken from their company. Values can be 'unverified' or "
    "'inferred': say so when it matters, and never present a guess as a fact."
)

server = MCPServer("ConnectIQ", instructions=INSTRUCTIONS, version="1.0.0")
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)


class NotConfigured(Exception):
    pass


def _owner(db: Session) -> uuid.UUID:
    email = (get_settings().mcp_owner_email or "").strip().lower()
    if not email:
        raise NotConfigured(
            "ConnectIQ's connector is off: set MCP_OWNER_EMAIL to your ConnectIQ login email."
        )
    owner = db.scalar(
        select(User.id).where(func.lower(User.email) == email, User.deletion_requested_at.is_(None))
    )
    if owner is None:
        raise NotConfigured("No ConnectIQ account has the email in MCP_OWNER_EMAIL.")
    return owner


def _today() -> date:
    try:
        zone = ZoneInfo(get_settings().mcp_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return datetime.now(zone).date()


@contextmanager
def _read_only() -> Iterator[Session]:
    db = new_session()
    try:
        db.execute(text("SET TRANSACTION READ ONLY"))
        yield db
    finally:
        db.rollback()
        db.close()


def _call(fn: Callable[[Session, uuid.UUID], dict[str, Any]]) -> dict[str, Any]:
    """Run one tool in a read-only transaction for the configured user; errors become messages."""
    try:
        with _read_only() as db:
            return fn(db, _owner(db))
    except NotConfigured as exc:
        return {"error": str(exc)}
    except OperationalError:
        return {"error": "ConnectIQ's database isn't reachable. Is ConnectIQ running (docker compose up -d)?"}
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        return {"error": f"Invalid argument {where}: {first.get('msg')}"}


def _limit(value: int) -> int:
    return max(1, min(value, get_settings().mcp_max_rows))


def _brief(row: ContactRow, labels: dict[str, str]) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.full_name,
        "position": row.position,
        "company": row.company_name,
        "country": row.country,
        "city": row.city,
        "country_is": (row.field_status or {}).get("country"),
        "seniority": SENIORITY_LABELS.get(row.seniority, row.seniority),
        "categories": [labels.get(k, k) for k in row.categories],
        "connected_on": row.connected_on.isoformat() if row.connected_on else None,
        "messages": {"sent": row.messages_sent, "received": row.messages_received},
        "profile_url": row.profile_url,
    }


@server.tool(annotations=READ_ONLY)
def find_people(
    text: str | None = None,
    country: str | None = None,
    city: str | None = None,
    company: str | None = None,
    industry: str | None = None,
    seniority: list[str] | None = None,
    contacted: Literal["any", "never", "yes"] = "any",
    connected_from: date | None = None,
    connected_to: date | None = None,
    sort: Literal["name", "connected_on", "company"] = "name",
    limit: int = 20,
) -> dict[str, Any]:
    """Find people in the user's network. All filters combine (AND).

    text: words in the name, title or company (e.g. "AI engineer", "recruiter").
    country: where the person lives, a country name or code (UAE, United Arab Emirates, PK). Exact, never widened.
    city: where the person lives (Dubai, Lahore). Spellings are standardised.
    company: the company name contains this. industry: their company's industry contains this (e.g. "software").
    seniority: any of entry, mid, senior, director, executive, unknown.
    contacted: "never" for people never in outreach, "yes" for people the user has contacted.
    Returns the total and up to `limit` people (max 50). Emails are never included.
    """

    def run(db: Session, owner: uuid.UUID) -> dict[str, Any]:
        named = countries.normalize(country) if country else None
        if country and named is None:
            return {"error": f"'{country}' isn't a country. Ask which country is meant."}
        bad = [s for s in (seniority or []) if s not in SENIORITY_KEYS]
        if bad:
            return {"error": f"Unknown seniority {bad}; use any of {', '.join(SENIORITY_KEYS)}."}
        industries: tuple[str, ...] = ()
        if industry:
            industries = tuple(
                i
                for i in db.scalars(
                    select(Company.industry)
                    .where(Company.owner_id == owner, Company.industry.ilike(f"%{industry.strip()}%"))
                    .distinct()
                ).all()
                if i
            )
            if not industries:
                return {
                    "total": 0,
                    "people": [],
                    "note": f"No company in the network has an industry like '{industry}'.",
                }
        f = contacts.ContactFilters(
            q=text.strip() if text and text.strip() else None,
            country=(named,) if named else (),
            city=(c,) if city and (c := standard_city(city)) else (),
            company_name=company.strip() if company and company.strip() else None,
            industries=industries,
            seniority=tuple(seniority or ()),
            outreach=()
            if contacted == "any"
            else (("none",) if contacted == "never" else tuple(OUTREACH_LABELS)),
            connected_from=connected_from,
            connected_to=connected_to,
        )
        if city and not f.city:
            return {"error": f"'{city}' isn't a city name."}
        rows, total = contacts.list_contacts(
            db, owner, f, PageParams(1, _limit(limit)), Sort(None if sort == "name" else sort, "asc")
        )
        labels = category_labels(db, owner)
        return {"total": total, "shown": len(rows), "people": [_brief(r, labels) for r in rows]}

    return _call(run)


@server.tool(annotations=READ_ONLY)
def person_details(person_id: str) -> dict[str, Any]:
    """Everything ConnectIQ knows about one person (id from find_people or daily_priorities): each field with how
    sure it is (verified, unverified, inferred, unknown) and where it came from, their company with industry and
    headquarters, message counts, and outreach history. No emails."""

    def run(db: Session, owner: uuid.UUID) -> dict[str, Any]:
        try:
            pid = uuid.UUID(person_id)
        except ValueError:
            return {"error": "person_id must be an id from find_people or daily_priorities."}
        c = db.scalar(select(Contact).where(Contact.owner_id == owner, Contact.id == pid))
        if c is None:
            return {"error": "No person with that id."}
        detail = contacts.contact_detail(db, owner, pid)
        labels = category_labels(db, owner)
        company = db.get(Company, c.company_id) if c.company_id else None
        threads = db.scalars(
            select(Outreach)
            .where(Outreach.owner_id == owner, Outreach.contact_id == pid)
            .order_by(Outreach.created_at)
        ).all()
        return {
            "id": str(c.id),
            "name": c.full_name,
            "profile_url": c.profile_url,
            "connected_on": c.connected_on.isoformat() if c.connected_on else None,
            "seniority": SENIORITY_LABELS.get(detail.seniority, detail.seniority),
            "categories": [labels.get(k, k) for k in detail.categories],
            "fields": [
                {"field": f.field, "value": f.value, "is": f.state, "source": f.source}
                for f in detail.fields
                if f.field != "email"
            ],
            "company": {
                "name": company.name,
                "industry": company.industry,
                "headquarters_country": company.hq_country,
                "size": company.size_band,
                "website": company.website,
            }
            if company
            else None,
            "messages": {
                "sent": c.messages_sent,
                "received": c.messages_received,
                "last": c.last_message_at.date().isoformat() if c.last_message_at else None,
            },
            "outreach": [
                {
                    "purpose": o.purpose,
                    "channel": o.channel,
                    "status": OUTREACH_LABELS.get(o.status, o.status),
                    "response": o.response,
                    "last_contacted": o.last_contacted_at.date().isoformat() if o.last_contacted_at else None,
                    "next_follow_up": o.next_follow_up_on.isoformat() if o.next_follow_up_on else None,
                    "follow_up_reason": o.follow_up_reason,
                }
                for o in threads
            ],
        }

    return _call(run)


@server.tool(annotations=READ_ONLY)
def network_breakdown(
    by: Literal["country", "city", "industry"] = "country", limit: int = 20
) -> dict[str, Any]:
    """How the user's network splits by where people live (country or city) or by their company's industry,
    largest first, with how many people have no value yet."""

    def run(db: Session, owner: uuid.UUID) -> dict[str, Any]:
        facets = contacts.facets(db, owner)
        total = int(
            db.scalar(select(func.count()).select_from(Contact).where(Contact.owner_id == owner)) or 0
        )
        if by == "country":
            items = sorted(((c.name, c.count) for c in facets.countries if c.count), key=lambda x: -x[1])
            known = sum(n for _, n in items)
            out = [{"country": k, "people": n} for k, n in items[: _limit(limit)]]
        elif by == "city":
            known = sum(c.count for c in facets.cities)
            out = [
                {"city": c.name, "country": c.country, "people": c.count}
                for c in facets.cities[: _limit(limit)]
            ]
        else:
            known = sum(i.count for i in facets.industries)
            out = [{"industry": i.label, "people": i.count} for i in facets.industries[: _limit(limit)]]
        return {"people_in_network": total, f"without_{by}": total - known, "groups": out}

    return _call(run)


@server.tool(annotations=READ_ONLY)
def daily_priorities(
    goal: str = "expand_network", country: str | None = None, text: str | None = None, limit: int = 15
) -> dict[str, Any]:
    """Who to focus on for a goal, from the user's latest Daily Priorities ranking, best first, with the score's
    reasons and the recommended next step. Scores rank people for this goal; they are not a probability of a job.

    goal: one of the goal keys listed by this tool's error when unknown, e.g. remote_jobs_pakistan,
    international_remote_jobs, full_time_jobs, freelance_contract, founders, recruiters_hiring_managers,
    referrals, consulting_clients, startup_collaborators, follow_up_existing, expand_network.
    country: only people who live there. text: words in the name, title or company.
    """

    def run(db: Session, owner: uuid.UUID) -> dict[str, Any]:
        if goal not in BY_KEY:
            return {"error": "Unknown goal.", "goals": {o.key: o.label for o in OBJECTIVES}}
        named = countries.normalize(country) if country else None
        if country and named is None:
            return {"error": f"'{country}' isn't a country."}
        rows, total, model = priorities.ranking(
            db, owner, goal, countries=(named,) if named else (), q=text, limit=_limit(limit)
        )
        if model is None or (total == 0 and not (named or text)):
            return {
                "goal": BY_KEY[goal].label,
                "error": "No ranking yet for this goal: run it on Daily Priorities.",
            }
        return {
            "goal": BY_KEY[goal].label,
            "total": total,
            "people": [
                {
                    "id": str(c.id),
                    "name": c.full_name,
                    "position": c.position,
                    "company": c.company_name,
                    "country": c.country,
                    "score": s.score,
                    "confidence": s.confidence,
                    "parts": s.dimensions,
                    "missing": s.missing,
                    "next_step": s.recommended_action,
                    "profile_url": c.profile_url,
                }
                for s, c, _status in rows
            ],
        }

    return _call(run)


@server.tool(annotations=READ_ONLY)
def my_activity(
    period: Literal["today", "this_week", "last_7_days", "this_month", "last_30_days"] = "this_week",
) -> dict[str, Any]:
    """What the user did and has to do: who they emailed or messaged and whether they replied, job applications,
    where they wait for a response, overdue follow-ups, completed work and next steps. No message text."""
    return _call(
        lambda db, owner: assist_tools.activity_summary(
            db, owner, _today(), assist_tools.ActivityArgs(period=period)
        )
    )


@server.tool(annotations=READ_ONLY)
def linkedin_posts(
    which: Literal[
        "next", "this_week", "next_week", "day", "search", "recently_published", "ideas"
    ] = "this_week",
    weekday: str | None = None,
    on_date: date | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    """The user's own LinkedIn posts in Content Studio, with full text and status: the next one, this or next
    week's (Monday to Sunday), one day (weekday of this week, or on_date), a search (text), recently published,
    or unplanned ideas. Quote the saved text; never present a rewrite as the saved post."""
    return _call(
        lambda db, owner: assist_tools.posts_summary(
            db,
            owner,
            _today(),
            assist_tools.PostsArgs.model_validate(
                {"which": which, "weekday": weekday, "date": on_date, "text": text}
            ),
        )
    )


def main() -> None:
    # stdout carries the protocol: every log line goes to stderr.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(message)s")
    server.run("stdio")


if __name__ == "__main__":
    main()

"""Chat about one job's results, and research one person on request.

The model answers only from what the tools return (tools.py). Research runs only when the user presses the button:
the server searches the web, and the model summarizes those results with numbered sources.
Nothing is stored; the chat history lives in the browser and is sent with each question.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import ConflictError, RateLimitedError, UnprocessableError, not_found
from app.core.logging import get_logger
from app.modules.assist import matching, tools
from app.modules.assist.provider import get_provider
from app.modules.assist.search import WebResult, get_search
from app.modules.connections.models import Connection
from app.modules.jobs.models import ProcessingJob
from app.modules.usage import service as usage

log = get_logger(__name__)
TOOL_RESULT_CHARS = 12_000
MAX_CALLS_PER_STEP = 4
RESEARCH_RESULTS = 10  # asked of the person search; most are dropped by matching
COMPANY_RESULTS = 5
MAX_PERSON_SOURCES = 5
MAX_COMPANY_SOURCES = 3
MAX_POSSIBLE = 5
MAX_CARDS = 20

SYSTEM_PROMPT = """You are the assistant inside ConnectIQ, an app that sorts a person's LinkedIn connections.
You answer questions about the connections in ONE uploaded file, and about the user's own activity, using only the
tools you are given.
Today is {today}. This file has {count} connections.

Rules:
- Every fact about people must come from a tool result in this conversation. Never guess or invent people,
  titles, companies, numbers or dates. If the tools find nothing, say so plainly.
- Use search_connections for lists and counts ("how many founders"): its "total" is the exact count.
- When you list people, write "Name, Position at Company", at most 10 in the text. Write each person's full name
  exactly as the tools give it: the screen shows a card for every person you name.
- When the user asks about someone mentioned earlier, look them up again with a tool instead of relying on memory.
- You can't browse the web, and you never research anyone yourself. When the user asks you to research someone or
  wants more than ConnectIQ has, find them with search_connections (text = their name), write their full name, and
  tell the user to press "Research" on their card. If several people match, list them so the user can pick.
- For what the user did or has to do (who they emailed or messaged, replies, job applications, where they are
  waiting for a response, overdue follow-ups, what they completed, what to do next), use my_activity with the
  period the question means ("this week" = this_week). Answer only from its result; it has no message text.
- For the user's own LinkedIn posts (the next post, this week's posts, a given day's post, a post to improve),
  use linkedin_posts and quote the saved text. Never invent a post or present a new text as the saved one. A
  suggested improvement is only a suggestion: say they can keep it with Improve in Content Studio.
- You don't have anyone's email address.
- Be brief. Plain text only: no markdown, no asterisks, no headings, no tables. Answer in the user's language."""

RESEARCH_PROMPT = """You write a short brief about one professional contact for the user, who is connected to
them on LinkedIn. ConnectIQ has already checked the web results: those under "About the person" name this person
together with their company, and those under "About the company" are about their company. Use only these results
and cite them like [1].
Write two short paragraphs:
1. The person: their current role and what the results say about their professional work. If there are no results
   about the person, write only: "No web results clearly about this person were found."
2. The company: what it does (products or services, customers, size or stage, location), as the results say. If
   there are no results about the company, write only: "No web results about the company were found."
- At most 4 sentences per paragraph. Facts from the results only: no praise, guesses or advice.
- Leave out personal life, family, addresses, phone numbers and emails, even if the results mention them.
- Plain text only: no markdown, asterisks, headings or lists."""


@dataclass
class ChatResult:
    reply: str
    steps: list[tools.Step] = field(default_factory=list)
    people: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    about: Literal["person", "company"]


@dataclass
class ResearchResult:
    person: dict[str, Any]
    queries: list[str]
    summary: str
    sources: list[Source]
    possible: list[Source] = field(default_factory=list)


def _limit(redis: Redis, key: str, allowed: int, window: int, code: str, message: str) -> None:
    """A fixed-window counter per user. Fails open when Redis is down, like the login limit."""
    try:
        count = int(redis.incr(key))
        if count == 1:
            redis.expire(key, window)
        if count > allowed:
            ttl = int(redis.ttl(key) or window)
            raise RateLimitedError(code, message, retry_after=ttl if ttl > 0 else window)
    except RedisError:
        log.warning("assist.limit_unavailable")


def _owner_key(owner_id: uuid.UUID) -> str:
    return hashlib.sha256(str(owner_id).encode()).hexdigest()[:24]


def _complete(
    provider: Any,
    owner_id: uuid.UUID,
    feature: str,
    messages: list[dict[str, Any]],
    defs: list[dict[str, Any]],
) -> Any:
    """One model call, counted on the usage page whether it succeeds or not."""
    try:
        reply = provider.complete(messages, defs)
    except Exception:
        usage.record(owner_id, feature, "model", provider.name, getattr(provider, "model", None), ok=False)
        raise
    usage.record(
        owner_id,
        feature,
        "model",
        provider.name,
        getattr(provider, "model", None),
        reply.input_tokens,
        reply.output_tokens,
    )
    return reply


def _require_provider() -> Any:
    provider = get_provider()
    if provider is None:
        raise ConflictError(
            "assist.off",
            "The assistant is off. Set ASSIST_PROVIDER (and GROQ_API_KEY for Groq) in .env and restart ConnectIQ.",
        )
    return provider


def chat(
    session: Session,
    redis: Redis,
    owner_id: uuid.UUID,
    job: ProcessingJob,
    labels: dict[str, str],
    history: list[dict[str, str]],
) -> ChatResult:
    provider = _require_provider()
    s = get_settings()
    _limit(
        redis,
        f"assist:q:{_owner_key(owner_id)}",
        s.assist_questions_per_hour,
        3600,
        "assist.too_many_questions",
        "That's a lot of questions in one hour. Wait a little and try again.",
    )
    ctx = tools.Context(session=session, owner_id=owner_id, job=job, labels=labels)
    system = SYSTEM_PROMPT.format(today=datetime.now(UTC).date().isoformat(), count=job.valid_rows)
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}, *history]
    definitions = tools.definitions(labels)
    steps: list[tools.Step] = []
    for _ in range(s.assist_max_steps):
        reply = _complete(provider, owner_id, "chat", messages, definitions)
        if not reply.tool_calls:
            log.info("assist.answered", provider=provider.name, steps=len(steps))
            text = plain_text(reply.content or "I don't have an answer to that.")
            return ChatResult(text, steps, _cards(ctx, text))
        calls = reply.tool_calls[:MAX_CALLS_PER_STEP]
        messages.append(
            {
                "role": "assistant",
                "content": reply.content or "",
                "tool_calls": [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                    for c in calls
                ],
            }
        )
        for call in calls:
            result, step = tools.run(ctx, call.name, call.arguments)
            steps.append(step)
            text = json.dumps(result, ensure_ascii=False, default=str)
            if len(text) > TOOL_RESULT_CHARS:
                text = text[:TOOL_RESULT_CHARS] + ' ..."(cut: ask for fewer people)"'
            messages.append({"role": "tool", "tool_call_id": call.id, "content": text})
    log.info("assist.step_limit", provider=provider.name, steps=len(steps))
    return ChatResult(
        "I couldn't finish that in a few steps. Try a narrower question, for example one category at a time.",
        steps,
        list(ctx.people.values())[:MAX_CARDS],
    )


def plain_text(text: str) -> str:
    """Models write markdown even when told not to; the screen shows plain text, so drop the markers."""
    text = re.sub(r"\*{2,}|_{2,}", "", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    return re.sub(r"(?m)^(\s*)\*\s+", r"\1- ", text)


def _cards(ctx: tools.Context, reply: str) -> list[dict[str, Any]]:
    """A card for every person the answer names, in the order it names them, so Research is always one click away.

    People the tools returned come first. The model sometimes names people from earlier answers without looking
    them up again; those are found by name in this file (two-word names or longer, to avoid matching ordinary
    words). If the answer names nobody, the people the tools returned are shown, as before."""
    folded = matching.fold(reply)
    words = set(folded.split())
    named: dict[str, tuple[int, dict[str, Any]]] = {}
    for p in ctx.people.values():
        at = matching.name_position(folded, matching.name_tokens(p["name"]))
        if at >= 0:
            named[p["id"]] = (at, p)
    candidates = ctx.session.execute(
        select(Connection.id, Connection.full_name).where(
            Connection.owner_id == ctx.owner_id,
            Connection.job_id == ctx.job.id,
            Connection.full_name.is_not(None),
        )
    ).all()
    found: dict[uuid.UUID, int] = {}
    for cid, name in candidates:
        tokens = matching.name_tokens(name)
        if len(tokens) < 2 or str(cid) in named or tokens[-1] not in words or tokens[0] not in words:
            continue
        at = matching.name_position(folded, tokens)
        if at >= 0:
            found[cid] = at
        if len(found) >= MAX_CARDS:
            break
    if found:
        rows = ctx.session.scalars(select(Connection).where(Connection.id.in_(found.keys()))).all()
        for row in rows:
            brief = tools.person_brief(row, ctx.labels)
            named[brief["id"]] = (found[row.id], brief)
    if not named:
        return list(ctx.people.values())[:MAX_CARDS]
    return [p for _, p in sorted(named.values(), key=lambda item: item[0])][:MAX_CARDS]


def research(
    session: Session,
    redis: Redis,
    owner_id: uuid.UUID,
    job: ProcessingJob,
    labels: dict[str, str],
    connection_id: uuid.UUID,
) -> ResearchResult:
    provider = _require_provider()
    search = get_search()
    if search is None:
        raise ConflictError(
            "research.off", "Research is off. Set TAVILY_API_KEY in .env and restart ConnectIQ."
        )
    person = session.scalars(
        select(Connection).where(
            Connection.owner_id == owner_id, Connection.job_id == job.id, Connection.id == connection_id
        )
    ).first()
    if person is None:
        raise not_found()
    tokens = matching.name_tokens(person.full_name)
    if not person.full_name or not tokens:
        raise UnprocessableError("research.no_name", "This connection has no name to search for.")
    s = get_settings()
    _limit(
        redis,
        f"assist:r:{_owner_key(owner_id)}:{datetime.now(UTC).date().isoformat()}",
        s.assist_research_per_day,
        86_400,
        "research.too_many",
        f"You can research {s.assist_research_per_day} people a day. Try again tomorrow.",
    )
    queries: list[str] = []

    def run(query: str, max_results: int) -> list[WebResult]:
        queries.append(query[:300])
        try:
            found = search.search(query[:300], max_results)
        except Exception:
            usage.record(owner_id, "research", "search", "tavily", ok=False)
            raise
        usage.record(owner_id, "research", "search", "tavily")
        return found

    name = person.full_name.split(",")[0].strip()
    company = matching.company_terms(person.company)
    seen: set[str] = set()
    about_person: list[WebResult] = []
    possible: list[WebResult] = []

    def sort_person_results(results: list[WebResult]) -> None:
        for r in results:
            if r.url in seen:
                continue
            match = matching.classify(r.title, r.url, r.snippet, tokens, company, person.profile_url)
            if match is not None:
                seen.add(r.url)
                (about_person if match == "person" else possible).append(r)

    if company is not None:
        sort_person_results(run(f'"{name}" "{person.company}"', RESEARCH_RESULTS))
        if not about_person:  # quotes are only a hint to the engine; a plainer query sometimes finds more
            sort_person_results(
                run(f"{name} {person.company} {person.position or ''}".strip(), RESEARCH_RESULTS)
            )
    else:
        sort_person_results(run(f'"{name}" {person.position or ""}'.strip(), RESEARCH_RESULTS))

    # Many companies share a name ("Northgate Consulting" is several firms). A company page is used only when it is
    # linked to the confirmed person: the same website as a page about them, or it names them. Other pages with the
    # company's name are listed as possibly a different company, never summarized.
    about_company: list[WebResult] = []
    other_companies: list[WebResult] = []
    if company is not None:
        person_sites = {matching.site(r.url) for r in about_person}
        person_text = matching.fold(" ".join(f"{r.url} {r.snippet}" for r in about_person))
        for r in run(f'"{person.company}" company', COMPANY_RESULTS):
            if r.url in seen or not matching.about_company(r.title, r.url, r.snippet, company):
                continue
            seen.add(r.url)
            site = matching.site(r.url)
            linked = bool(about_person) and (
                site in person_sites
                or matching.mentions_person(matching.fold(f"{r.title} {r.snippet}"), tokens)
                or (bool(site) and f" {matching.fold(site)} " in f" {person_text} ")
            )
            (about_company if linked else other_companies).append(r)

    sources = [Source(r.title, r.url, "person") for r in about_person[:MAX_PERSON_SOURCES]]
    sources += [Source(r.title, r.url, "company") for r in about_company[:MAX_COMPANY_SOURCES]]
    maybe = [Source(r.title, r.url, "person") for r in possible[:MAX_POSSIBLE]]
    maybe += [Source(r.title, r.url, "company") for r in other_companies[:MAX_POSSIBLE]]
    brief = tools.person_brief(person, labels)
    log.info(
        "research.searched",
        person_results=len(about_person),
        company_results=len(about_company),
        possible=len(maybe),
        searches=len(queries),
    )
    if not sources:
        if company is None:
            summary = (
                "Nothing found that can be confirmed as this person. Their company in your file is missing or too "
                "general to check against, and many people share a name."
            )
        else:
            summary = f"No web results mention both {name} and {person.company}."
        if any(p.about == "person" for p in maybe):
            summary += " The pages below mention someone with the same name; they may be someone else."
        if any(p.about == "company" for p in maybe):
            summary += (
                f" Pages about companies named {person.company} are listed too, but nothing links them to this"
                " person, so they may be a different company."
            )
        return ResearchResult(brief, queries, summary, [], maybe)

    def block(results: list[WebResult], first: int) -> str:
        if not results:
            return "(none)"
        return "\n\n".join(
            f"[{i}] {r.title}\n{r.url}\n{r.snippet}" for i, r in enumerate(results, start=first)
        )

    person_part = about_person[:MAX_PERSON_SOURCES]
    company_part = about_company[:MAX_COMPANY_SOURCES]
    facts = f"Name: {name}\nPosition: {person.position or 'unknown'}\nCompany: {person.company or 'unknown'}"
    reply = _complete(
        provider,
        owner_id,
        "research",
        [
            {"role": "system", "content": RESEARCH_PROMPT},
            {
                "role": "user",
                "content": f"The contact, from ConnectIQ:\n{facts}\n\nAbout the person:\n{block(person_part, 1)}"
                f"\n\nAbout the company:\n{block(company_part, len(person_part) + 1)}",
            },
        ],
        [],
    )
    log.info("research.done", provider=provider.name)
    return ResearchResult(brief, queries, plain_text(reply.content or "No summary."), sources, maybe)

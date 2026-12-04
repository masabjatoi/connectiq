"""Chat about one job's results, and research one person on request.

The model answers only from what the tools return (tools.py). Research runs only when the user presses the button:
the server searches the web, and the model summarizes those results with numbered sources.
Nothing is stored; the chat history lives in the browser and is sent with each question.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import ConflictError, RateLimitedError, UnprocessableError, not_found
from app.core.logging import get_logger
from app.modules.assist import tools
from app.modules.assist.provider import get_provider
from app.modules.assist.search import WebResult, get_search
from app.modules.connections.models import Connection
from app.modules.jobs.models import ProcessingJob

log = get_logger(__name__)
TOOL_RESULT_CHARS = 12_000
MAX_CALLS_PER_STEP = 4
RESEARCH_RESULTS = 5

SYSTEM_PROMPT = """You are the assistant inside ConnectIQ, an app that sorts a person's LinkedIn connections.
You answer questions about the connections in ONE uploaded file, using only the tools you are given.
Today is {today}. This file has {count} connections.

Rules:
- Every fact about people must come from a tool result in this conversation. Never guess or invent people,
  titles, companies, numbers or dates. If the tools find nothing, say so plainly.
- Use search_connections for lists and counts ("how many founders"): its "total" is the exact count.
- When you list people, write "Name, Position at Company", at most 10 in the text; the screen shows all of them.
- You can't browse the web. If the user wants to know more about someone than ConnectIQ has, find the person and
  tell them to press "Research" on that person's card.
- You don't have anyone's email address.
- Be brief and plain. No tables. Answer in the user's language."""

RESEARCH_PROMPT = """You summarize public web search results about one professional contact, for the user who
is connected to them on LinkedIn. Use only the numbered results below. Cite them like [1] or [2].
- First say whether the results clearly refer to this person. They must match the name AND the company or the
  title; a common name alone is not enough. If they don't clearly match, say so and stop.
- Then, in at most 6 short sentences: what they do now, and what their company does (product, customers, stage),
  as the results describe it.
- Stick to their professional role and company. Leave out personal life, family, addresses, phone numbers and
  emails, even if the results mention them.
- Don't add anything the results don't say."""


@dataclass
class ChatResult:
    reply: str
    steps: list[tools.Step] = field(default_factory=list)
    people: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ResearchResult:
    person: dict[str, Any]
    query: str
    summary: str
    sources: list[WebResult]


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
        reply = provider.complete(messages, definitions)
        if not reply.tool_calls:
            log.info("assist.answered", provider=provider.name, steps=len(steps))
            return ChatResult(
                reply.content or "I don't have an answer to that.", steps, list(ctx.people.values())
            )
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
        list(ctx.people.values()),
    )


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
    if not person.full_name:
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
    query = " ".join(p for p in (f'"{person.full_name}"', person.company, person.position) if p)[:300]
    results = search.search(query, RESEARCH_RESULTS)
    brief = tools.person_brief(person, labels)
    if not results:
        return ResearchResult(brief, query, "The web search found nothing about this person.", [])
    numbered = "\n\n".join(f"[{i}] {r.title}\n{r.url}\n{r.snippet}" for i, r in enumerate(results, start=1))
    facts = f"Name: {person.full_name}\nPosition: {person.position or 'unknown'}\nCompany: {person.company or 'unknown'}"
    reply = provider.complete(
        [
            {"role": "system", "content": RESEARCH_PROMPT},
            {
                "role": "user",
                "content": f"The contact, from ConnectIQ:\n{facts}\n\nSearch results:\n{numbered}",
            },
        ],
        [],
    )
    log.info("research.done", provider=provider.name, results=len(results))
    return ResearchResult(brief, query, reply.content or "No summary.", results)

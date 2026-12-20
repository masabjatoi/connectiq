"""Assistant routes: status, chat about a job's results, research one person."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.core.redis import get_redis
from app.db.session import get_session
from app.modules.assist import service
from app.modules.assist.provider import Chain, get_provider
from app.modules.assist.search import get_search
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.career import service as career
from app.modules.jobs.router import completed_job
from app.modules.rules import service as rules_service

router = APIRouter(prefix="/api/v1", tags=["assist"])


class ModelOut(BaseModel):
    provider: str
    model: str
    resting_seconds: int  # 0 when ready; otherwise it failed lately and others are tried first


class StatusOut(BaseModel):
    chat: bool
    research: bool
    provider: str | None  # the main model's
    model: str | None
    models: list[ModelOut] = []  # the main model, then its fallbacks, in the order they're tried


class MessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatIn(BaseModel):
    # The conversation so far, oldest first, ending with the user's new question.
    messages: list[MessageIn] = Field(min_length=1, max_length=20)


class StepOut(BaseModel):
    tool: str
    arguments: dict[str, Any]
    summary: str


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str | None
    position: str | None
    company: str | None
    categories: list[str]
    seniority: str
    connected_on: str | None
    profile_url: str | None


class ChatOut(BaseModel):
    reply: str
    steps: list[StepOut]
    people: list[PersonOut]


class ResearchIn(BaseModel):
    connection_id: uuid.UUID


class SourceOut(BaseModel):
    number: int
    title: str
    url: str
    about: Literal["person", "company"]


class LinkOut(BaseModel):
    title: str
    url: str
    about: Literal["person", "company"]


class ResearchOut(BaseModel):
    person: PersonOut
    queries: list[str]
    summary: str
    sources: list[SourceOut]
    possible: list[LinkOut]
    saved_item_id: uuid.UUID | None = None  # kept under Saved & research, linked to the contact


@router.get("/assist/status", response_model=StatusOut)
def status(user: User = Depends(current_user)) -> StatusOut:
    provider = get_provider()
    models = (
        [ModelOut(provider=p, model=m, resting_seconds=round(r)) for p, m, r in provider.status()]
        if isinstance(provider, Chain)
        else ([ModelOut(provider=provider.name, model=provider.model, resting_seconds=0)] if provider else [])
    )
    return StatusOut(
        chat=provider is not None,
        research=provider is not None and get_search() is not None,
        provider=models[0].provider if models else None,
        model=models[0].model if models else None,
        models=models,
    )


@router.post("/jobs/{job_id}/assist/chat", response_model=ChatOut)
def chat(
    job_id: uuid.UUID, body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ChatOut:
    job = completed_job(db, user, job_id)
    if body.messages[-1].role != "user":
        raise UnprocessableError("assist.no_question", "The last message must be your question.")
    result = service.chat(
        db,
        get_redis(),
        user.id,
        job,
        rules_service.category_labels(db, user.id),
        [m.model_dump() for m in body.messages],
    )
    return ChatOut(
        reply=result.reply,
        steps=[StepOut(tool=s.tool, arguments=s.arguments, summary=s.summary) for s in result.steps],
        people=[PersonOut.model_validate(p) for p in result.people],
    )


@router.post("/jobs/{job_id}/assist/research", response_model=ResearchOut)
def research(
    job_id: uuid.UUID,
    body: ResearchIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ResearchOut:
    job = completed_job(db, user, job_id)
    result = service.research(
        db, get_redis(), user.id, job, rules_service.category_labels(db, user.id), body.connection_id
    )
    provider = get_provider()
    saved = career.save_research(
        db,
        user.id,
        body.connection_id,
        result.person.get("name") or "this person",
        result.summary,
        {
            "queries": result.queries,
            "sources": [{"title": r.title, "url": r.url, "about": r.about} for r in result.sources],
            "possible": [{"title": r.title, "url": r.url, "about": r.about} for r in result.possible],
            "model": provider.model if provider else None,
        },
    )
    db.commit()
    return ResearchOut(
        saved_item_id=saved.id,
        person=PersonOut.model_validate(result.person),
        queries=result.queries,
        summary=result.summary,
        sources=[
            SourceOut(number=i, title=r.title, url=r.url, about=r.about)
            for i, r in enumerate(result.sources, start=1)
        ],
        possible=[LinkOut(title=r.title, url=r.url, about=r.about) for r in result.possible],
    )

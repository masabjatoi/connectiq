"""Company research: industry, headquarters country, website and size, for companies your contacts work at.

Two steps, both optional and both cheap by design:
1. Classify: one model call per batch of company names (only names are sent: no people, no titles, no messages).
   Answers are `inferred` facts from the model's general knowledge, checked against fixed lists; "not sure" stays
   unknown.
2. Check on the web (off unless you ask): one search per company, then one small model call that may only use the
   search results. Values it supports become `unverified` facts with the page as evidence.

Nothing here can mark a value verified: you confirm it on the company page. Values you entered always win.
"""

import json
import re
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ValidationError, field_validator

from app.modules.assist.provider import AssistUnavailableError, Provider
from app.modules.assist.search import Search, WebResult
from app.modules.enrichment import geo
from app.modules.enrichment.company_facts import NewCompanyFact

PROMPT_VERSION = "company-classify-v1"
WEB_PROMPT_VERSION = "company-web-v1"
BATCH = 20

INDUSTRIES: tuple[str, ...] = (
    "Software & IT services",
    "AI & data",
    "Cybersecurity",
    "Fintech",
    "Banking & financial services",
    "Insurance",
    "Telecommunications",
    "E-commerce & retail",
    "Consulting & professional services",
    "Recruiting & staffing",
    "Education",
    "Healthcare & pharma",
    "Manufacturing",
    "Energy & utilities",
    "Oil & gas",
    "Media, marketing & advertising",
    "Gaming & entertainment",
    "Logistics & transportation",
    "Automotive",
    "Real estate & construction",
    "Food & consumer goods",
    "Hospitality & travel",
    "Government & public sector",
    "Non-profit",
    "Legal",
    "Agriculture",
    "Aerospace & defense",
    "Textiles & apparel",
)
SIZE_BANDS: tuple[str, ...] = (
    "2-10",
    "11-50",
    "51-200",
    "201-500",
    "501-1000",
    "1001-5000",
    "5001-10000",
    "10001+",
)
# Names that aren't a company to research.
NOT_COMPANIES = re.compile(
    r"^(self[- ]?employed|freelanc\w*|independent\w*|stealth\w*|confidential|unemployed|student|n/?a|none|"
    r"retired|various|looking for\b.*|open to work.*)$",
    re.I,
)
_CONFIDENCE = {"high": Decimal("0.80"), "medium": Decimal("0.60"), "low": Decimal("0.40")}
_INDUSTRY_KEYS = {i.casefold(): i for i in INDUSTRIES}


def researchable(name: str | None) -> bool:
    return bool(name and name.strip() and not NOT_COMPANIES.match(name.strip()))


class _Answer(BaseModel):
    """One company as the model described it. Anything off the lists is dropped, not stored."""

    id: int
    industry: str | None = None
    hq_country: str | None = None
    website: str | None = None
    size_band: str | None = None
    confidence: Literal["high", "medium", "low"] = "low"
    source_url: str | None = None

    @field_validator("industry", mode="before")
    @classmethod
    def _industry(cls, v: Any) -> str | None:
        return _INDUSTRY_KEYS.get(str(v).strip().casefold()) if v else None

    @field_validator("hq_country", mode="before")
    @classmethod
    def _country(cls, v: Any) -> str | None:
        value = geo.canonical(str(v)) if v else None
        return value if value in geo.KNOWN else None

    @field_validator("website", mode="before")
    @classmethod
    def _website(cls, v: Any) -> str | None:
        text = str(v or "").strip().lower()
        text = re.sub(r"^https?://", "", text).removeprefix("www.").split("/")[0]
        return text if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", text) else None

    @field_validator("size_band", mode="before")
    @classmethod
    def _size(cls, v: Any) -> str | None:
        return str(v).strip() if v and str(v).strip() in SIZE_BANDS else None

    @field_validator("source_url", mode="before")
    @classmethod
    def _url(cls, v: Any) -> str | None:
        text = str(v or "").strip()
        return text if text.lower().startswith(("https://", "http://")) else None


@dataclass(frozen=True)
class Usage:
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    searches: int = 0


_SYSTEM = (
    "You classify companies from general knowledge. You are given numbered company names as written on LinkedIn "
    "profiles. For each, answer only what you are confident about; use null when unsure or when the name is "
    "ambiguous, generic or could be several companies. Never guess from the name's language alone.\n"
    f"industry: exactly one of {json.dumps(INDUSTRIES)} or null.\n"
    "hq_country: the country of the company's headquarters (for a country branch named in the name, that "
    "country), as a full English country name, or null.\n"
    "website: the company's main domain like example.com, or null.\n"
    f"size_band: employees, one of {json.dumps(SIZE_BANDS)} or null.\n"
    'confidence: "high", "medium" or "low" for the answer as a whole.\n'
    'Reply with JSON only: {"companies": [{"id": 1, "industry": ..., "hq_country": ..., "website": ..., '
    '"size_band": ..., "confidence": ...}]}'
)

_WEB_SYSTEM = (
    "You extract facts about one company from web search results. Use ONLY the results given; if they don't "
    "clearly say something about this exact company, use null. Same fields and lists as before: "
    f"industry one of {json.dumps(INDUSTRIES)}; hq_country a full country name; website a domain; size_band one "
    f"of {json.dumps(SIZE_BANDS)}; confidence high/medium/low; source_url the result URL that supports the "
    'answer. Reply with JSON only: {"id": 1, "industry": ..., "hq_country": ..., "website": ..., '
    '"size_band": ..., "confidence": ..., "source_url": ...}'
)


def _json(text: str | None) -> Any:
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    start = min((i for i in (raw.find("{"), raw.find("[")) if i >= 0), default=-1)
    return json.loads(raw[start:]) if start >= 0 else None


def classify(provider: Provider, names: list[str]) -> tuple[dict[int, _Answer], Usage]:
    """Classify up to BATCH names. Returns answers by position (1-based) and the usage. Bad output -> {}."""
    numbered = "\n".join(f"{i}. {n}" for i, n in enumerate(names, start=1))
    reply = provider.complete(
        [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": numbered}], tools=[]
    )
    usage = Usage(1, reply.input_tokens, reply.output_tokens, 0)
    try:
        payload = _json(reply.content)
        rows = payload.get("companies", []) if isinstance(payload, dict) else payload
        answers = {}
        for row in rows or []:
            try:
                a = _Answer.model_validate(row)
            except ValidationError:
                continue
            if 1 <= a.id <= len(names):
                answers[a.id] = a
        return answers, usage
    except (ValueError, TypeError, AttributeError):
        return {}, usage


def check_on_web(
    provider: Provider, search: Search, name: str
) -> tuple[_Answer | None, list[WebResult], Usage]:
    results = search.search(f'"{name}" company headquarters industry', 4)
    if not results:
        return None, [], Usage(0, 0, 0, 1)
    listing = "\n\n".join(
        f"[{i}] {r.title}\n{r.url}\n{r.snippet[:500]}" for i, r in enumerate(results, start=1)
    )
    reply = provider.complete(
        [
            {"role": "system", "content": _WEB_SYSTEM},
            {"role": "user", "content": f"Company: {name}\n\nResults:\n{listing}"},
        ],
        tools=[],
    )
    usage = Usage(1, reply.input_tokens, reply.output_tokens, 1)
    try:
        payload = _json(reply.content)
        answer = _Answer.model_validate({**(payload or {}), "id": 1})
    except (ValueError, TypeError, ValidationError):
        return None, results, usage
    urls = {r.url for r in results}
    if answer.source_url not in urls:  # a page that wasn't in the results is not evidence
        answer = answer.model_copy(update={"source_url": None})
    return answer, results, usage


def facts_from(
    company_id: uuid.UUID, a: _Answer, *, web: bool, model: str, results: list[WebResult] | None = None
) -> list[NewCompanyFact]:
    """Turn an answer into facts. Web answers need a supporting page; without one they count as the model's."""
    supported = web and a.source_url is not None
    status, source = ("unverified", "research") if supported else ("inferred", "llm")
    actor = f"research:{WEB_PROMPT_VERSION}" if supported else f"llm:{PROMPT_VERSION}"
    excerpt = None
    if supported and results:
        excerpt = next((r.snippet[:400] for r in results if r.url == a.source_url), None)
    note = f"From web results ({model})" if supported else f"From {model}'s general knowledge, not checked"
    out = []
    for name in ("industry", "hq_country", "website", "size_band"):
        value = getattr(a, name)
        if value:
            out.append(
                NewCompanyFact(
                    company_id=company_id,
                    field=name,
                    value=value,
                    status=status,
                    source=source,
                    confidence=_CONFIDENCE[a.confidence],
                    note=note,
                    evidence_url=a.source_url if supported else None,
                    evidence_excerpt=excerpt if supported else f"{model}, {PROMPT_VERSION}",
                    evidence_kind="url" if supported else "llm_output",
                    actor=actor,
                )
            )
    return out


def pause(seconds: float) -> None:
    """Between model calls, to stay inside free-tier rate limits. Tests make it a no-op."""
    if seconds > 0:
        time.sleep(seconds)


__all__ = ["AssistUnavailableError", "INDUSTRIES", "SIZE_BANDS", "classify", "check_on_web", "facts_from"]

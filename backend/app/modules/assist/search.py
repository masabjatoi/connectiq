"""Web search for the Research button (Tavily). Tests install a fake with `set_search_for_tests`."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.config import get_settings
from app.core.logging import get_logger
from app.modules.assist.provider import AssistUnavailableError

log = get_logger(__name__)
SNIPPET_CHARS = 700
PAGE_CHARS = 6000


@dataclass(frozen=True)
class WebResult:
    title: str
    url: str
    snippet: str


class Search(Protocol):
    def search(self, query: str, max_results: int) -> list[WebResult]: ...

    def read(self, urls: list[str]) -> list[WebResult]:
        """The text of up to five public pages. The search service opens them, never this server."""
        ...


class Tavily:
    def __init__(self, api_key: str, timeout: float, base_url: str = "https://api.tavily.com") -> None:
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout

    def search(self, query: str, max_results: int) -> list[WebResult]:
        body = {"query": query, "max_results": max_results, "search_depth": "basic", "include_answer": False}
        return [
            WebResult(
                title=str(i.get("title") or "")[:200],
                url=str(i.get("url") or ""),
                snippet=" ".join(str(i.get("content") or "").split())[:SNIPPET_CHARS],
            )
            for i in self._post("/search", body)
            if str(i.get("url") or "").startswith(("https://", "http://"))
        ]

    def read(self, urls: list[str]) -> list[WebResult]:
        items = self._post("/extract", {"urls": urls[:5], "extract_depth": "basic", "format": "text"})
        return [
            WebResult(
                "", str(i.get("url") or ""), " ".join(str(i.get("raw_content") or "").split())[:PAGE_CHARS]
            )
            for i in items
            if i.get("raw_content")
        ]

    def _post(self, path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            response = httpx.post(self._base + path, json=body, headers=self._headers, timeout=self._timeout)
        except httpx.HTTPError as exc:
            log.warning("research.search_unreachable", error_type=type(exc).__name__)
            raise AssistUnavailableError(
                "research.unreachable", "The web search service can't be reached."
            ) from None
        if response.status_code in (401, 403):
            raise AssistUnavailableError("research.bad_key", "Tavily refused the API key. Check it in .env.")
        if response.status_code in (429, 432, 433):
            raise AssistUnavailableError("research.quota", "The web search quota is used up for now.")
        if response.status_code >= 400:
            log.warning("research.search_error", status=response.status_code)
            raise AssistUnavailableError("research.search_error", "The web search failed. Try again.")
        try:
            return [i for i in response.json().get("results") or [] if isinstance(i, dict)]
        except (ValueError, AttributeError):
            raise AssistUnavailableError(
                "research.search_error", "The web search sent an unreadable answer."
            ) from None


_override: Callable[[], Search | None] | None = None


def set_search_for_tests(factory: Callable[[], Search | None] | None) -> None:
    global _override
    _override = factory


def get_search() -> Search | None:
    if _override is not None:
        return _override()
    key = get_settings().tavily_api_key
    if key is None or not key.get_secret_value():
        return None
    s = get_settings()
    return Tavily(key.get_secret_value(), s.assist_timeout_seconds, s.tavily_base_url)

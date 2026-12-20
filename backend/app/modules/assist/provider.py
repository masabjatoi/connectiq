"""The language model, behind one small interface.

Groq and Ollama both serve the OpenAI chat-completions format with tool calling, so one client covers both.
Tests install a scripted fake with `set_provider_for_tests`. Message text is never logged.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.config import get_settings
from app.core.errors import AppError
from app.core.logging import get_logger

log = get_logger(__name__)


def _retry_after(value: str | None) -> float | None:
    """Seconds the provider asks us to wait, when it says so plainly."""
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        return None
    return seconds if seconds is not None and 0 <= seconds < 86400 else None


class AssistUnavailableError(AppError):
    """The model or the search service couldn't answer. 502: the problem is upstream, not the request."""

    status_code = 502


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON text, as the model wrote it


@dataclass(frozen=True)
class Reply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    name: str
    model: str

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply: ...


class OpenAICompatible:
    def __init__(self, name: str, base_url: str, model: str, api_key: str | None, timeout: float) -> None:
        self.name = name
        self.model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._timeout = timeout

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0.2}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        try:
            response = httpx.post(self._url, json=body, headers=self._headers, timeout=self._timeout)
        except httpx.TimeoutException:
            raise AssistUnavailableError(
                "assist.timeout", "The assistant took too long to answer. Try again."
            ) from None
        except httpx.HTTPError as exc:
            log.warning("assist.provider_unreachable", provider=self.name, error_type=type(exc).__name__)
            raise AssistUnavailableError(
                "assist.unreachable",
                f"The assistant ({self.name}) can't be reached. Check that it's running.",
            ) from None
        if response.status_code in (401, 403):
            raise AssistUnavailableError(
                "assist.bad_key", f"{self.name} refused the API key. Check it in .env."
            )
        if response.status_code == 429:
            raise AssistUnavailableError(
                "assist.provider_quota",
                f"{self.name}'s free quota is used up for now. Try again later.",
                details={"retry_after": _retry_after(response.headers.get("retry-after"))},
            )
        if response.status_code >= 400:
            log.warning("assist.provider_error", provider=self.name, status=response.status_code)
            raise AssistUnavailableError("assist.provider_error", "The assistant couldn't answer. Try again.")
        try:
            payload = response.json()
            message = payload["choices"][0]["message"]
            usage = payload.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AssistUnavailableError(
                "assist.provider_error", "The assistant sent an answer ConnectIQ can't read."
            ) from None
        calls = [
            ToolCall(
                id=str(c.get("id") or f"call_{i}"),
                name=str(c.get("function", {}).get("name", "")),
                arguments=str(c.get("function", {}).get("arguments") or "{}"),
            )
            for i, c in enumerate(message.get("tool_calls") or [])
        ]
        return Reply(
            content=message.get("content"),
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )


_override: Callable[[], Provider | None] | None = None


def set_provider_for_tests(factory: Callable[[], Provider | None] | None) -> None:
    global _override
    _override = factory


def get_provider() -> Provider | None:
    """The configured model, or None when the assistant is off."""
    if _override is not None:
        return _override()
    s = get_settings()
    if s.assist_provider == "groq":
        if s.groq_api_key is None or not s.groq_api_key.get_secret_value():
            return None
        return OpenAICompatible(
            "Groq", s.groq_base_url, s.groq_model, s.groq_api_key.get_secret_value(), s.assist_timeout_seconds
        )
    if s.assist_provider == "ollama":
        return OpenAICompatible("Ollama", s.ollama_base_url, s.ollama_model, None, s.assist_timeout_seconds)
    return None

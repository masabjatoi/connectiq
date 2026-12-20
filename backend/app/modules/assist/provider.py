"""The language model, behind one small interface.

Groq, Ollama and the fallback providers all serve the OpenAI chat-completions format with tool calling, so one
client covers them. `Chain` tries the configured models in order, so one model running out of quota or going down
doesn't stop the assistant.
Tests install a scripted fake with `set_provider_for_tests`. Message text is never logged.
"""

import time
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
    # Provider data that must come back with the call: Gemini's thought signature is refused when missing (400).
    extra: dict[str, Any] | None = None

    def as_message(self) -> dict[str, Any]:
        """The call as it goes back in the assistant message that made it."""
        out: dict[str, Any] = {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": self.arguments},
        }
        if self.extra:
            out["extra_content"] = self.extra
        return out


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
    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: str | None,
        timeout: float,
        *,
        keeps_extra: bool = False,
    ) -> None:
        self.name = name
        self.model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._timeout = timeout
        self._keeps_extra = (
            keeps_extra  # only Gemini reads tool calls' extra_content; others may refuse the field
        )

    def _outgoing(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if self._keeps_extra:
            return messages
        return [
            {
                **m,
                "tool_calls": [{k: v for k, v in c.items() if k != "extra_content"} for c in m["tool_calls"]],
            }
            if m.get("tool_calls")
            else m
            for m in messages
        ]

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        body: dict[str, Any] = {"model": self.model, "messages": self._outgoing(messages), "temperature": 0.2}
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
                extra=c.get("extra_content") if isinstance(c.get("extra_content"), dict) else None,
            )
            for i, c in enumerate(message.get("tool_calls") or [])
        ]
        return Reply(
            content=message.get("content"),
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )


# Providers a fallback can name: their OpenAI-compatible address and the setting that holds their key.
PROVIDERS: dict[str, tuple[str, str, str | None]] = {
    # key: (display name, base URL or the setting holding it, setting holding the API key; None = no key)
    "groq": ("Groq", "groq_base_url", "groq_api_key"),
    "ollama": ("Ollama", "ollama_base_url", None),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "openrouter_api_key"),
    "cerebras": ("Cerebras", "https://api.cerebras.ai/v1", "cerebras_api_key"),
    "gemini": ("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini_api_key"),
    "mistral": ("Mistral", "https://api.mistral.ai/v1", "mistral_api_key"),
}
# How long a model that failed is passed over, by the reason it failed (seconds), unless it said how long.
REST_SECONDS = {
    "assist.provider_quota": 60.0,
    "assist.timeout": 30.0,
    "assist.unreachable": 30.0,
    "assist.provider_error": 30.0,
    "assist.bad_key": 3600.0,
}


class Chain:
    """Models tried in order: when one fails, the next answers the same request.

    `name` and `model` are those of the model that answered last, so usage records name the one actually used.
    A model that failed rests for a while (its own retry-after when it gave one) and is tried after the others;
    when every model is resting they are all tried anyway, so a short wait never turns into a refusal.
    """

    def __init__(self, models: list[Provider], clock: Callable[[], float] = time.monotonic) -> None:
        self.models = models
        self.name = models[0].name
        self.model = models[0].model
        self._clock = clock
        self._resting: dict[tuple[str, str], float] = {}

    def _order(self) -> list[Provider]:
        now = self._clock()
        ready = [m for m in self.models if self._resting.get((m.name, m.model), 0.0) <= now]
        resting = sorted(
            (m for m in self.models if m not in ready), key=lambda m: self._resting[(m.name, m.model)]
        )
        return ready + resting

    def status(self) -> list[tuple[str, str, float]]:
        """Each model in order, with the seconds it still rests (0 when it's ready)."""
        now = self._clock()
        return [
            (m.name, m.model, max(0.0, self._resting.get((m.name, m.model), 0.0) - now)) for m in self.models
        ]

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        errors: list[AssistUnavailableError] = []
        for m in self._order():
            self.name, self.model = m.name, m.model
            try:
                reply = m.complete(messages, tools)
            except AssistUnavailableError as exc:
                wait = (exc.details or {}).get("retry_after") if exc.code == "assist.provider_quota" else None
                rest = (
                    float(wait)
                    if isinstance(wait, int | float) and wait > 0
                    else REST_SECONDS.get(exc.code, 30.0)
                )
                self._resting[(m.name, m.model)] = self._clock() + rest
                log.warning("assist.fallback", provider=m.name, model=m.model, reason=exc.code)
                errors.append(exc)
                continue
            self._resting.pop((m.name, m.model), None)
            return reply
        raise _worst(errors)


def _worst(errors: list[AssistUnavailableError]) -> AssistUnavailableError:
    """The error to report when every model failed: a used-up quota (with the soonest retry) before anything else."""
    quotas = [e for e in errors if e.code == "assist.provider_quota"]
    if quotas and len(quotas) == len(errors):
        waits = [w for e in quotas if isinstance(w := (e.details or {}).get("retry_after"), int | float)]
        return AssistUnavailableError(
            "assist.provider_quota",
            "Every AI model's free quota is used up for now. Try again later.",
            details={"retry_after": min(waits) if waits else None},
        )
    return errors[-1]


def _secret(value: Any) -> str | None:
    text = value.get_secret_value() if value is not None else None
    return text or None


def _model(provider: str, model: str) -> Provider | None:
    """One "provider:model" entry, or None when the provider is unknown or its key isn't set."""
    known = PROVIDERS.get(provider.strip().lower())
    if known is None or not model.strip():
        return None
    s = get_settings()
    label, base, key_setting = known
    base_url = base if base.startswith("http") else str(getattr(s, base))
    key = _secret(getattr(s, key_setting)) if key_setting else None
    if key_setting and key is None:
        return None
    return OpenAICompatible(
        label,
        base_url,
        model.strip(),
        key,
        s.assist_timeout_seconds,
        keeps_extra=provider.strip().lower() == "gemini",
    )


def fallbacks(text: str) -> list[tuple[str, str]]:
    """ "groq:openai/gpt-oss-20b, openrouter:x/y:free" -> [("groq", "openai/gpt-oss-20b"), ("openrouter", "x/y:free")]."""
    out = []
    for item in text.split(","):
        provider, _, model = item.strip().partition(":")
        if provider and model:
            out.append((provider.strip().lower(), model.strip()))
    return out


_override: Callable[[], Provider | None] | None = None


def set_provider_for_tests(factory: Callable[[], Provider | None] | None) -> None:
    global _override
    _override = factory


_chain: Chain | None = None
_chain_key: tuple[Any, ...] | None = None


def get_provider() -> Provider | None:
    """The configured model with its fallbacks, or None when the assistant is off.

    The same chain is reused while the settings stay the same, so a model that just ran out of quota keeps
    resting between requests in this process.
    """
    global _chain, _chain_key
    if _override is not None:
        return _override()
    s = get_settings()
    if s.assist_provider == "groq":
        main = _model("groq", s.groq_model)
    elif s.assist_provider == "ollama":
        main = _model("ollama", s.ollama_model)
    else:
        return None
    if main is None:
        return None
    models: list[Provider] = [main]
    for provider, model in fallbacks(s.assist_fallbacks):
        m = _model(provider, model)
        if m is not None and all((m.name, m.model) != (x.name, x.model) for x in models):
            models.append(m)
    key = tuple((m.name, m.model) for m in models)
    if _chain is None or _chain_key != key:
        _chain, _chain_key = Chain(models), key
    return _chain

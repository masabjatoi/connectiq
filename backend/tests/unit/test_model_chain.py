"""Model fallback: when one model fails, the next answers the same request. No network."""

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import SecretStr

from app.modules.assist.provider import AssistUnavailableError, Chain, Reply, fallbacks, get_provider


class Model:
    """A scripted model: each call takes the next outcome (a reply text, or an error to raise)."""

    def __init__(self, name: str, model: str, *outcomes: str | AssistUnavailableError) -> None:
        self.name, self.model = name, model
        self.outcomes = list(outcomes)
        self.calls = 0

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else "ok"
        if isinstance(outcome, AssistUnavailableError):
            raise outcome
        return Reply(content=outcome)


def quota(retry_after: float | None = None) -> AssistUnavailableError:
    return AssistUnavailableError("assist.provider_quota", "used up", details={"retry_after": retry_after})


def down() -> AssistUnavailableError:
    return AssistUnavailableError("assist.unreachable", "down")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_next_model_answers_and_is_the_one_recorded() -> None:
    a, b = Model("Groq", "big", quota(30)), Model("Groq", "small", "from small")
    chain = Chain([a, b], clock=Clock())
    reply = chain.complete([], [])
    assert reply.content == "from small"
    assert (chain.name, chain.model) == ("Groq", "small")  # usage records name the model that answered
    assert (a.calls, b.calls) == (1, 1)


def test_a_failed_model_rests_then_comes_back() -> None:
    clock = Clock()
    a, b = Model("Groq", "big", quota(30), "big again"), Model("Groq", "small", "s1", "s2")
    chain = Chain([a, b], clock=clock)
    chain.complete([], [])
    assert [round(r) for _, _, r in chain.status()] == [30, 0]

    assert chain.complete([], []).content == "s2"  # the big model is still resting: not even tried
    assert a.calls == 1

    clock.now += 31
    assert chain.complete([], []).content == "big again"  # rested: first again
    assert (chain.model, a.calls) == ("big", 2)


def test_when_every_model_rests_they_are_still_tried() -> None:
    a, b = Model("Groq", "big", quota(60)), Model("Groq", "small", down())
    chain = Chain([a, b], clock=Clock())
    with pytest.raises(AssistUnavailableError):
        chain.complete([], [])
    # Both rest now (big for 60 s, small for 30 s). The one whose rest ends first is tried first, so a short
    # wait never turns into a refusal.
    assert chain.complete([], []).content == "ok"
    assert (chain.model, a.calls, b.calls) == ("small", 1, 2)


def test_every_quota_used_up_reports_the_soonest_retry() -> None:
    chain = Chain([Model("Groq", "big", quota(120)), Model("Groq", "small", quota(45))], clock=Clock())
    with pytest.raises(AssistUnavailableError) as exc:
        chain.complete([], [])
    assert exc.value.code == "assist.provider_quota"
    assert exc.value.details["retry_after"] == 45


def test_a_mix_of_failures_reports_the_last() -> None:
    chain = Chain([Model("Groq", "big", quota(10)), Model("Gemini", "flash", down())], clock=Clock())
    with pytest.raises(AssistUnavailableError) as exc:
        chain.complete([], [])
    assert exc.value.code == "assist.unreachable"


def test_fallback_list_parsing() -> None:
    assert fallbacks(" groq:openai/gpt-oss-20b , OpenRouter:meta/llama:free,, bad, :x ") == [
        ("groq", "openai/gpt-oss-20b"),
        ("openrouter", "meta/llama:free"),
    ]


def test_chain_from_settings_skips_models_without_a_key(settings_override: Callable[..., None]) -> None:
    settings_override(
        assist_provider="groq",
        groq_api_key=SecretStr("k"),
        groq_model="openai/gpt-oss-120b",
        assist_fallbacks="groq:openai/gpt-oss-20b, gemini:gemini-flash, groq:openai/gpt-oss-120b, nope:x",
        gemini_api_key=None,
    )
    chain = get_provider()
    assert isinstance(chain, Chain)
    assert [(m.name, m.model) for m in chain.models] == [
        ("Groq", "openai/gpt-oss-120b"),
        ("Groq", "openai/gpt-oss-20b"),
    ]
    assert get_provider() is chain  # reused, so resting models stay resting between requests

    settings_override(gemini_api_key=SecretStr("g"))
    chain = get_provider()
    assert isinstance(chain, Chain)
    assert [m.name for m in chain.models] == ["Groq", "Groq", "Gemini"]

    settings_override(assist_fallbacks="")
    chain = get_provider()
    assert isinstance(chain, Chain) and len(chain.models) == 1

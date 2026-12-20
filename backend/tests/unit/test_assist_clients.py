"""The HTTP clients for the model and the web search, with httpx.post replaced: no network."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.modules.assist import provider as provider_module
from app.modules.assist import search as search_module
from app.modules.assist.provider import AssistUnavailableError, OpenAICompatible, get_provider
from app.modules.assist.search import Tavily, get_search

Sent = list[dict[str, Any]]


def fake_post(monkeypatch: pytest.MonkeyPatch, module: Any, answer: Callable[[], httpx.Response]) -> Sent:
    sent: Sent = []

    def post(url: str, *, json: Any, headers: dict[str, str], timeout: float) -> httpx.Response:  # noqa: A002
        sent.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return answer()

    monkeypatch.setattr(module.httpx, "post", post)
    return sent


def ok(body: dict[str, Any]) -> Callable[[], httpx.Response]:
    return lambda: httpx.Response(200, json=body)


def test_model_request_and_tool_call_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = fake_post(
        monkeypatch,
        provider_module,
        ok(
            {
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_9",
                                    "type": "function",
                                    "function": {"name": "overview", "arguments": "{}"},
                                }
                            ],
                        }
                    }
                ]
            }
        ),
    )
    client = OpenAICompatible("Groq", "https://api.groq.com/openai/v1/", "m1", "secret-key", 30)
    reply = client.complete(
        [{"role": "user", "content": "hi"}], [{"type": "function", "function": {"name": "overview"}}]
    )
    assert (
        reply.content is None
        and reply.tool_calls[0].name == "overview"
        and reply.tool_calls[0].id == "call_9"
    )
    [request] = sent
    assert request["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert request["headers"] == {"Authorization": "Bearer secret-key"}
    assert request["json"]["model"] == "m1" and request["json"]["tool_choice"] == "auto"
    assert request["timeout"] == 30


def test_model_without_tools_or_key(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = fake_post(monkeypatch, provider_module, ok({"choices": [{"message": {"content": "Hello"}}]}))
    reply = OpenAICompatible("Ollama", "http://host:11434/v1", "qwen", None, 5).complete([], [])
    assert reply.content == "Hello" and reply.tool_calls == []
    assert sent[0]["headers"] == {} and "tools" not in sent[0]["json"]


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (lambda: httpx.Response(401, json={}), "assist.bad_key"),
        (lambda: httpx.Response(429, json={}), "assist.provider_quota"),
        (lambda: httpx.Response(500, text="boom"), "assist.provider_error"),
        (lambda: httpx.Response(200, text="not json"), "assist.provider_error"),
        (lambda: httpx.Response(200, json={"choices": []}), "assist.provider_error"),
    ],
)
def test_model_errors(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[], httpx.Response], code: str
) -> None:
    fake_post(monkeypatch, provider_module, answer)
    with pytest.raises(AssistUnavailableError) as raised:
        OpenAICompatible("Groq", "https://x/v1", "m", "k", 5).complete([], [])
    assert raised.value.code == code and raised.value.status_code == 502


def test_a_rate_limit_says_how_long_to_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_post(
        monkeypatch, provider_module, lambda: httpx.Response(429, json={}, headers={"retry-after": "7"})
    )
    with pytest.raises(AssistUnavailableError) as raised:
        OpenAICompatible("Groq", "https://x/v1", "m", "k", 5).complete([], [])
    assert raised.value.details == {"retry_after": 7.0}
    fake_post(
        monkeypatch, provider_module, lambda: httpx.Response(429, json={}, headers={"retry-after": "soon"})
    )
    with pytest.raises(AssistUnavailableError) as raised:
        OpenAICompatible("Groq", "https://x/v1", "m", "k", 5).complete([], [])
    assert raised.value.details == {"retry_after": None}


@pytest.mark.parametrize(
    ("error", "code"),
    [(httpx.ReadTimeout("slow"), "assist.timeout"), (httpx.ConnectError("refused"), "assist.unreachable")],
)
def test_model_network_errors(monkeypatch: pytest.MonkeyPatch, error: Exception, code: str) -> None:
    def post(*_: Any, **__: Any) -> httpx.Response:
        raise error

    monkeypatch.setattr(provider_module.httpx, "post", post)
    with pytest.raises(AssistUnavailableError) as raised:
        OpenAICompatible("Ollama", "http://x/v1", "m", None, 5).complete([], [])
    assert raised.value.code == code


def test_tavily_request_and_results(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = fake_post(
        monkeypatch,
        search_module,
        ok(
            {
                "results": [
                    {"title": "A", "url": "https://a.example", "content": "  one\n two  "},
                    {"title": "Bad", "url": "javascript:alert(1)", "content": "x"},
                ]
            }
        ),
    )
    results = Tavily("tv-key", 10).search('"Eve Day" Gamma', 5)
    assert [(r.title, r.url, r.snippet) for r in results] == [("A", "https://a.example", "one two")]
    assert sent[0]["url"] == "https://api.tavily.com/search"
    assert sent[0]["headers"] == {"Authorization": "Bearer tv-key"}
    assert sent[0]["json"] == {
        "query": '"Eve Day" Gamma',
        "max_results": 5,
        "search_depth": "basic",
        "include_answer": False,
    }


@pytest.mark.parametrize(
    ("status", "code"), [(401, "research.bad_key"), (432, "research.quota"), (500, "research.search_error")]
)
def test_tavily_errors(monkeypatch: pytest.MonkeyPatch, status: int, code: str) -> None:
    fake_post(monkeypatch, search_module, lambda: httpx.Response(status, json={}))
    with pytest.raises(AssistUnavailableError) as raised:
        Tavily("k", 5).search("q", 1)
    assert raised.value.code == code


def test_which_provider_from_settings(settings_override: Callable[..., None]) -> None:
    settings_override(assist_provider="off")
    assert get_provider() is None
    settings_override(assist_provider="groq", groq_api_key=None)
    assert get_provider() is None  # Groq without a key stays off
    settings_override(assist_provider="groq", groq_api_key=SecretStr("k"), groq_model="openai/gpt-oss-120b")
    groq = get_provider()
    assert groq is not None and (groq.name, groq.model) == ("Groq", "openai/gpt-oss-120b")
    settings_override(assist_provider="ollama", ollama_model="qwen3:8b")
    ollama = get_provider()
    assert ollama is not None and (ollama.name, ollama.model) == ("Ollama", "qwen3:8b")
    settings_override(tavily_api_key=None)
    assert get_search() is None
    settings_override(tavily_api_key=SecretStr("tv"))
    assert isinstance(get_search(), Tavily)


def test_keys_never_appear_in_settings_output(settings_override: Callable[..., None]) -> None:
    from app.config import get_settings

    settings_override(groq_api_key=SecretStr("gsk_live_secret"), tavily_api_key=SecretStr("tvly-secret"))
    shown = json.dumps(get_settings().model_dump(mode="json")) + repr(get_settings())
    assert "gsk_live_secret" not in shown and "tvly-secret" not in shown


def test_plain_text_drops_markdown_markers() -> None:
    from app.modules.assist.service import plain_text

    text = (
        "## Founders\nYou have **50 founders** at __Acme__.\n* Northgate\n- Orbit Pay\nPress ***Research***."
    )
    assert (
        plain_text(text)
        == "Founders\nYou have 50 founders at Acme.\n- Northgate\n- Orbit Pay\nPress Research."
    )

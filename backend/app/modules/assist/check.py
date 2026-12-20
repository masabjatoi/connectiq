"""Check the assistant's live connections: `docker compose exec api python -m app.modules.assist.check`.

Sends no data about your connections: the model is asked to add two numbers with a tool, and the web search
looks up a public company. Prints what worked; never prints keys. Exit code 0 only if everything set up works.
"""

import json
import sys

from app.config import get_settings
from app.modules.assist.provider import AssistUnavailableError, Chain, Provider, get_provider
from app.modules.assist.search import get_search

ADD_TOOL = {
    "type": "function",
    "function": {
        "name": "add",
        "description": "Add two numbers.",
        "parameters": {
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
    },
}


def check_model() -> bool:
    provider = get_provider()
    s = get_settings()
    if provider is None:
        print(f"Model: OFF (ASSIST_PROVIDER={s.assist_provider}; Groq also needs GROQ_API_KEY)")
        return False
    models = provider.models if isinstance(provider, Chain) else [provider]
    results = [_check_one(m, fallback=i > 0) for i, m in enumerate(models)]
    return results[0] or any(results)


def _check_one(provider: Provider, *, fallback: bool) -> bool:
    print(f"{'Fallback' if fallback else 'Model'}: {provider.name}, {provider.model}")
    messages: list[dict[str, object]] = [
        {"role": "system", "content": "Use the add tool for arithmetic, then answer with just the number."},
        {"role": "user", "content": "What is 2 plus 3?"},
    ]
    try:
        first = provider.complete(messages, [ADD_TOOL])
        if not first.tool_calls or first.tool_calls[0].name != "add":
            print("  FAILED: the model answered without calling the tool. Tool use is needed for chat.")
            print("  Try a larger model (for Ollama, e.g. qwen3:8b or llama3.1:8b).")
            return False
        call = first.tool_calls[0]
        args = json.loads(call.arguments)
        print(f"  OK: called add({args.get('a')}, {args.get('b')})")
        messages.append(
            {
                "role": "assistant",
                "content": first.content or "",
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": "add", "arguments": call.arguments},
                    }
                ],
            }
        )
        messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps({"result": 5})})
        second = provider.complete(messages, [ADD_TOOL])
        print(f"  OK: final answer {(second.content or '').strip()[:60]!r}")
        return True
    except (AssistUnavailableError, ValueError) as exc:
        print(f"  FAILED: {getattr(exc, 'message', str(exc))}")
        return False


def check_search() -> bool | None:
    search = get_search()
    if search is None:
        print("Research: OFF (set TAVILY_API_KEY to turn it on)")
        return None
    try:
        results = search.search("Anthropic AI company", 1)
    except AssistUnavailableError as exc:
        print(f"Research: FAILED: {exc.message}")
        return False
    print(f"Research: OK, Tavily answered with {len(results)} result(s)")
    return True


def main() -> int:
    model_ok = check_model()
    search_ok = check_search()
    return 0 if model_ok and search_ok is not False else 1


if __name__ == "__main__":
    sys.exit(main())

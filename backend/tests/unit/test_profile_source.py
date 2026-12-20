"""Reading Bright Data profile records, and the HTTP client's answers to each kind of response."""

from typing import Any

import httpx
import pytest

from app.modules.enrichment import brightdata
from app.modules.enrichment.brightdata import BrightData, ProviderError
from app.modules.enrichment.profiles import parse

URL = "https://www.linkedin.com/in/lena-l"


@pytest.mark.parametrize(
    ("record", "country", "city"),
    [
        ({"input_url": URL, "country_code": "PK", "city": "Lahore, Punjab, Pakistan"}, "Pakistan", "Lahore"),
        ({"input": {"url": URL}, "country_code": "ae", "location": "Dubai"}, "United Arab Emirates", "Dubai"),
        ({"url": URL + "/", "location": "Greater Lahore Area, Pakistan"}, "Pakistan", "Lahore"),
        ({"input_url": URL, "country_code": "GB", "location": "United Kingdom"}, "United Kingdom", None),
        ({"input_url": URL, "location": "Springfield"}, None, None),  # no country: no city either
        ({"input_url": URL}, None, None),
    ],
)
def test_parse_location(record: dict[str, Any], country: str | None, city: str | None) -> None:
    found = parse(record)
    assert found is not None and found.key == "in/lena-l" and not found.failed
    assert (found.country, found.city) == (country, city)


def test_parse_errors_and_strangers() -> None:
    failed = parse({"input": {"url": URL}, "error": "Page not found", "error_code": "dead_page"})
    assert failed is not None and failed.failed and failed.country is None
    assert parse({"input_url": "https://example.com/someone", "country_code": "PK"}) is None
    assert parse({"country_code": "PK"}) is None


def _answer(monkeypatch: pytest.MonkeyPatch, response: httpx.Response, seen: list[dict[str, Any]]) -> None:
    def request(method: str, url: str, **kwargs: Any) -> httpx.Response:
        seen.append({"method": method, "url": url, **kwargs})
        return response

    monkeypatch.setattr(brightdata.httpx, "request", request)


def test_trigger_sends_only_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []
    _answer(monkeypatch, httpx.Response(200, json={"snapshot_id": "s_1"}), seen)
    client = BrightData("key", "gd_x", 5)
    assert client.trigger([URL]) == "s_1"
    call = seen[0]
    assert call["method"] == "POST" and call["url"].endswith("/datasets/v3/trigger")
    assert call["params"]["dataset_id"] == "gd_x" and call["json"] == {"input": [{"url": URL}]}
    assert call["headers"] == {"Authorization": "Bearer key"}


def test_download_not_ready_and_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    client = BrightData("key", "gd_x", 5)
    _answer(monkeypatch, httpx.Response(202, json={"status": "building", "message": "try again"}), [])
    assert client.download("s_1") is None
    _answer(monkeypatch, httpx.Response(409, json={"error": "not ready"}), [])
    assert client.download("s_1") is None
    _answer(monkeypatch, httpx.Response(200, json=[{"input_url": URL}, "junk"]), [])
    assert client.download("s_1") == [{"input_url": URL}]
    _answer(monkeypatch, httpx.Response(200, json={"status": "ready"}), [])
    assert client.progress("s_1") == "ready"
    _answer(monkeypatch, httpx.Response(404, json={"error": "Snapshot not found"}), [])
    assert client.progress("s_1") == "failed"


@pytest.mark.parametrize(
    ("response", "code", "wait"),
    [
        (httpx.Response(401, json={}), "profiles.bad_key", None),
        (httpx.Response(402, json={}), "profiles.no_credit", None),
        (httpx.Response(429, json={}, headers={"retry-after": "12"}), "profiles.rate_limited", 12.0),
        (httpx.Response(503, text="down"), "profiles.provider_error", 30),
    ],
)
def test_errors(
    monkeypatch: pytest.MonkeyPatch, response: httpx.Response, code: str, wait: float | None
) -> None:
    _answer(monkeypatch, response, [])
    with pytest.raises(ProviderError) as raised:
        BrightData("key", "gd_x", 5).trigger([URL])
    assert raised.value.code == code and raised.value.retry_after == wait


def test_network_failure_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    def request(*_: Any, **__: Any) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(brightdata.httpx, "request", request)
    with pytest.raises(ProviderError) as raised:
        BrightData("key", "gd_x", 5).progress("s_1")
    assert raised.value.code == "profiles.unreachable" and raised.value.retry_after == 30


@pytest.mark.parametrize("name", ["BRIGHTDATA_API_KEY", "BRIGHT_DATA_API_KEY"])
def test_key_is_read_under_either_name(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    from app.config import Settings

    monkeypatch.delenv("BRIGHTDATA_API_KEY", raising=False)
    monkeypatch.delenv("BRIGHT_DATA_API_KEY", raising=False)
    monkeypatch.setenv(name, "k-123")
    key = Settings(_env_file=None).brightdata_api_key  # type: ignore[call-arg]
    assert key is not None and key.get_secret_value() == "k-123"


def test_an_empty_price_means_no_price(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import Settings

    monkeypatch.setenv("BRIGHTDATA_PRICE_PER_PROFILE", "")
    assert Settings(_env_file=None).brightdata_price_per_profile is None  # type: ignore[call-arg]

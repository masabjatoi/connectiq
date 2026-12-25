"""Bright Data's Web Scraper API, for public LinkedIn profiles and posts collected by URL. Tests install a fake.

Bright Data collects the pages logged out, on its own infrastructure: no LinkedIn account, cookie or browser of
the user's is involved. Only the URLs are sent. Collection is asynchronous: `trigger` returns a snapshot id,
`progress` says when it is ready, and `download` returns one record per URL (a failed URL comes back as a record
with `error_code`, and is not charged).
"""

from collections.abc import Callable
from typing import Any, Protocol

import httpx

from app.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
BASE_URL = "https://api.brightdata.com/datasets/v3"


class ProviderError(Exception):
    """Bright Data refused or failed. `retry_after` is set when waiting a little should fix it."""

    def __init__(self, code: str, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retry_after = retry_after


class ProfileSource(Protocol):
    name: str

    def trigger(self, urls: list[str]) -> str: ...

    def progress(self, snapshot_id: str) -> str: ...

    def download(self, snapshot_id: str) -> list[dict[str, Any]] | None: ...


def _retry_after(response: httpx.Response, default: float) -> float:
    try:
        return max(1.0, min(float(response.headers.get("retry-after", default)), 600.0))
    except ValueError:
        return default


class BrightData:
    name = "Bright Data"

    def __init__(self, api_key: str, dataset_id: str, timeout: float, base_url: str = BASE_URL) -> None:
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._dataset = dataset_id
        self._timeout = timeout

    def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = httpx.request(
                method, f"{self._base}{path}", headers=self._headers, timeout=self._timeout, **kwargs
            )
        except httpx.HTTPError as exc:
            log.warning("profiles.unreachable", error_type=type(exc).__name__)
            raise ProviderError(
                "profiles.unreachable", "Bright Data can't be reached.", retry_after=30
            ) from None
        if response.status_code in (401, 403):
            raise ProviderError("profiles.bad_key", "Bright Data refused the API key. Check it in .env.")
        if response.status_code == 402:
            raise ProviderError("profiles.no_credit", "Your Bright Data balance or free credits are used up.")
        if response.status_code == 429:
            raise ProviderError(
                "profiles.rate_limited",
                "Bright Data asked to slow down.",
                retry_after=_retry_after(response, 60),
            )
        if response.status_code >= 500:
            log.warning("profiles.provider_error", status=response.status_code)
            raise ProviderError("profiles.provider_error", "Bright Data had a problem.", retry_after=30)
        return response

    def trigger(self, urls: list[str]) -> str:
        response = self._call(
            "POST",
            "/trigger",
            params={"dataset_id": self._dataset, "include_errors": "true", "format": "json"},
            json={"input": [{"url": u} for u in urls]},
        )
        if response.status_code >= 400:
            reason = " ".join(response.text.split())[:200]  # Bright Data's own words; never holds the key
            log.warning("profiles.trigger_refused", status=response.status_code, reason=reason)
            raise ProviderError(
                "profiles.refused", f"Bright Data didn't accept the request: {reason or 'no reason given'}."
            )
        try:
            snapshot = str(response.json()["snapshot_id"])
        except (ValueError, KeyError, TypeError):
            raise ProviderError("profiles.provider_error", "Bright Data sent an unreadable answer.") from None
        return snapshot

    def progress(self, snapshot_id: str) -> str:
        response = self._call("GET", f"/progress/{snapshot_id}")
        if response.status_code == 404:
            return "failed"
        try:
            return str(response.json().get("status") or "running")
        except (ValueError, AttributeError):
            return "running"

    def download(self, snapshot_id: str) -> list[dict[str, Any]] | None:
        response = self._call("GET", f"/snapshot/{snapshot_id}", params={"format": "json"})
        if response.status_code in (202, 409):
            return None  # not ready yet
        if response.status_code >= 400:
            raise ProviderError("profiles.provider_error", "Bright Data couldn't send the results.")
        try:
            data = response.json()
        except ValueError:
            raise ProviderError("profiles.provider_error", "Bright Data sent unreadable results.") from None
        if isinstance(data, dict):  # a single record, or a status message
            return None if "status" in data and "message" in data else [data]
        return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


_override: Callable[[], ProfileSource | None] | None = None


def set_source_for_tests(factory: Callable[[], ProfileSource | None] | None) -> None:
    global _override
    _override = factory


def get_source(dataset: str | None = None) -> ProfileSource | None:
    """Public profiles, or another of Bright Data's datasets."""
    if _override is not None:
        return _override()
    s = get_settings()
    key = s.brightdata_api_key
    if key is None or not key.get_secret_value():
        return None
    return BrightData(
        key.get_secret_value(), dataset or s.brightdata_profiles_dataset, s.brightdata_timeout_seconds
    )

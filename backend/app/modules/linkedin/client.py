"""LinkedIn's official REST API: OAuth 2.0 (authorization code), OpenID userinfo, and the Posts API.

Only documented endpoints, called with the member's own access token. Every failure is turned into a
`LinkedInError` with a `kind` that says what is safe to do next:

- auth:         the token is invalid or expired -> reconnect; never retry.
- permission:   LinkedIn refused this permission (403) -> show which permission is missing.
- rate_limited: 429 -> the request was not accepted; safe to retry later.
- unreachable:  no connection was made -> nothing was sent; safe to retry.
- ambiguous:    a timeout, a broken connection or a 5xx after connecting -> LinkedIn may have created the post; a person must
                check before anyone retries, so a post is never published twice.
- invalid:      any other 4xx -> fix the content or settings; retrying won't help.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import get_settings

USERINFO_PATH = "/v2/userinfo"
POSTS_PATH = "/rest/posts"
MAX_COMMENTARY = 3000


class LinkedInError(Exception):
    def __init__(
        self, kind: str, message: str, status: int | None = None, retry_after: int | None = None
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status
        self.retry_after = retry_after


@dataclass(frozen=True)
class Tokens:
    access_token: str
    expires_at: datetime | None
    scopes: list[str]
    refresh_token: str | None
    refresh_expires_at: datetime | None


@dataclass(frozen=True)
class Member:
    member_id: str
    name: str | None
    email: str | None
    picture_url: str | None


def configured() -> bool:
    s = get_settings()
    return bool(s.linkedin_client_id and s.linkedin_client_secret)


def authorize_url(state: str) -> str:
    s = get_settings()
    query = {
        "response_type": "code",
        "client_id": s.linkedin_client_id or "",
        "redirect_uri": s.linkedin_redirect_uri,
        "state": state,
        "scope": s.linkedin_scopes,
    }
    return f"{get_settings().linkedin_authorize_url}?{urlencode(query)}"


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"LinkedIn answered {response.status_code}."
    text = body.get("message") or body.get("error_description") or body.get("error") or ""
    return str(text)[:300] or f"LinkedIn answered {response.status_code}."


def _classify(response: httpx.Response) -> LinkedInError:
    status = response.status_code
    message = _message(response)
    if status == 401:
        return LinkedInError("auth", message, status)
    if status == 403:
        return LinkedInError("permission", message, status)
    if status == 429:
        raw = response.headers.get("retry-after", "")
        return LinkedInError("rate_limited", message, status, int(raw) if raw.isdigit() else None)
    if status >= 500:
        return LinkedInError("ambiguous", message, status)
    return LinkedInError("invalid", message, status)


def _send(method: str, url: str, **kwargs: Any) -> httpx.Response:
    try:
        return httpx.request(method, url, timeout=get_settings().linkedin_timeout_seconds, **kwargs)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        # No connection was made, so nothing was sent.
        raise LinkedInError("unreachable", "LinkedIn couldn't be reached.") from exc
    except httpx.TimeoutException as exc:
        # The request may have arrived: for a write that means "unknown", never "not done".
        raise LinkedInError("ambiguous", "LinkedIn didn't answer in time.") from exc
    except httpx.HTTPError as exc:
        # The connection broke after it was made (cut while sending or reading): unknown as well.
        raise LinkedInError("ambiguous", "The connection to LinkedIn broke before it answered.") from exc


def _tokens(body: dict[str, Any], now: datetime) -> Tokens:
    def at(seconds: Any) -> datetime | None:
        return (
            now + timedelta(seconds=int(seconds))
            if isinstance(seconds, int | str) and str(seconds).isdigit()
            else None
        )

    token = body.get("access_token")
    if not isinstance(token, str) or not token:
        raise LinkedInError("invalid", "LinkedIn didn't return an access token.")
    scopes = [s for s in str(body.get("scope", "")).replace(",", " ").split() if s]
    return Tokens(
        access_token=token,
        expires_at=at(body.get("expires_in")),
        scopes=scopes,
        refresh_token=body.get("refresh_token") or None,
        refresh_expires_at=at(body.get("refresh_token_expires_in")),
    )


def _token_request(form: dict[str, str]) -> Tokens:
    s = get_settings()
    secret = s.linkedin_client_secret.get_secret_value() if s.linkedin_client_secret else ""
    response = _send(
        "POST",
        get_settings().linkedin_token_url,
        data={**form, "client_id": s.linkedin_client_id or "", "client_secret": secret},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if response.status_code != 200:
        error = _classify(response)
        # A refused code or refresh token means "sign in again", whatever status LinkedIn used.
        raise LinkedInError(
            "auth" if response.status_code in (400, 401) else error.kind, error.message, response.status_code
        )
    return _tokens(response.json(), datetime.now(UTC))


def exchange_code(code: str) -> Tokens:
    return _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": get_settings().linkedin_redirect_uri,
        }
    )


def refresh(refresh_token: str) -> Tokens:
    return _token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})


def userinfo(access_token: str) -> Member:
    response = _send(
        "GET",
        get_settings().linkedin_api_url + USERINFO_PATH,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.status_code != 200:
        raise _classify(response)
    body = response.json()
    sub = body.get("sub")
    if not isinstance(sub, str) or not sub:
        raise LinkedInError("invalid", "LinkedIn didn't say who signed in.")
    return Member(
        member_id=sub,
        name=body.get("name") or None,
        email=body.get("email") or None,
        picture_url=body.get("picture") or None,
    )


def create_post(access_token: str, member_id: str, commentary: str, visibility: str = "PUBLIC") -> str:
    """Publish a text post as the member. Returns the post urn LinkedIn sends in `x-restli-id`."""
    if not commentary.strip() or len(commentary) > MAX_COMMENTARY:
        raise LinkedInError("invalid", f"A post needs 1 to {MAX_COMMENTARY} characters.")
    body = {
        "author": f"urn:li:person:{member_id}",
        "commentary": commentary,
        "visibility": visibility,
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    response = _send(
        "POST",
        get_settings().linkedin_api_url + POSTS_PATH,
        json=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "LinkedIn-Version": get_settings().linkedin_api_version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        },
    )
    if response.status_code != 201:
        raise _classify(response)
    urn = str(response.headers.get("x-restli-id", "")).strip()
    if not urn:
        # Created, but without an id we can't prove which post it is: a person confirms it.
        raise LinkedInError("ambiguous", "LinkedIn accepted the post but didn't return its id.", 201)
    return urn


def post_url(urn: str) -> str:
    return f"https://www.linkedin.com/feed/update/{urn}/"

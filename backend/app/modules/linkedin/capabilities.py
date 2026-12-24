"""What ConnectIQ can do with LinkedIn right now, and why not when it can't.

Decided from what LinkedIn actually granted (the token response's `scope`), never from what was requested, and
from LinkedIn's published product rules (Microsoft Learn, checked 2026-12-23): Sign In with OpenID Connect and
Share on LinkedIn are self-serve; reading your own posts, organization pages, connections and messages are not
available to ordinary apps. A feature that depends on a missing capability shows the reason instead of a button.
"""

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class Capability:
    key: str
    label: str
    available: bool
    reason: str | None  # why not, when unavailable
    action: str | None  # what you can do about it


@dataclass(frozen=True)
class _Spec:
    key: str
    label: str
    scopes: tuple[str, ...]  # all needed; empty = never offered to ordinary apps
    restricted_reason: str | None
    alternative: str | None


SPECS = (
    _Spec("identity", "Know which LinkedIn account is connected", ("openid", "profile"), None, None),
    _Spec("email", "Read the account's email address", ("email",), None, None),
    _Spec("publish_member", "Publish posts as you", ("w_member_social",), None, None),
    _Spec(
        "publish_organization",
        "Publish as a company page",
        ("w_organization_social",),
        "Needs LinkedIn's Community Management API, which LinkedIn grants only after reviewing the app.",
        "Apply for the Community Management API in the LinkedIn developer portal, then reconnect.",
    ),
    _Spec(
        "read_posts",
        "Read your posts' likes and comments",
        ("r_member_social",),
        "LinkedIn restricts r_member_social to approved partners.",
        "Record results by hand on the post, or keep using LinkedIn's own analytics.",
    ),
    _Spec(
        "connections",
        "Read your connections",
        (),
        "LinkedIn offers no connections API to ordinary apps.",
        "Import your LinkedIn data export (Settings, Imports); ConnectIQ keeps it as your contacts.",
    ),
    _Spec(
        "messages",
        "Read or send LinkedIn messages",
        (),
        "LinkedIn offers no messaging API to ordinary apps.",
        "Import messages from your data export, log a conversation by hand, and send from LinkedIn yourself.",
    ),
)


def evaluate(
    granted: list[str] | None,
    *,
    configured: bool,
    status: str | None,
    expires_at: datetime | None,
    now: datetime | None = None,
) -> list[Capability]:
    now = now or datetime.now(UTC)
    usable = status == "connected" and (expires_at is None or expires_at > now)
    scopes = set(granted or [])
    out: list[Capability] = []
    for spec in SPECS:
        granted_here = usable and set(spec.scopes) <= scopes
        # Setting LinkedIn up or reconnecting wouldn't bring a restricted feature, so its own reason comes first.
        if spec.restricted_reason and not (spec.scopes and granted_here):
            out.append(Capability(spec.key, spec.label, False, spec.restricted_reason, spec.alternative))
        elif not configured:
            out.append(
                Capability(
                    spec.key,
                    spec.label,
                    False,
                    "Available once LinkedIn is set up.",
                    None,  # the steps are in the page's "What to do next"
                )
            )
        elif status is None:
            out.append(
                Capability(
                    spec.key, spec.label, False, "No LinkedIn account is connected.", "Connect LinkedIn."
                )
            )
        elif not usable:
            out.append(
                Capability(
                    spec.key, spec.label, False, "The LinkedIn connection has expired.", "Reconnect LinkedIn."
                )
            )
        elif not granted_here:
            missing = ", ".join(sorted(set(spec.scopes) - scopes))
            out.append(
                Capability(
                    spec.key,
                    spec.label,
                    False,
                    f"LinkedIn didn't grant {missing}.",
                    "Add the product that grants it to your LinkedIn app, then reconnect.",
                )
            )
        else:
            out.append(Capability(spec.key, spec.label, True, None, None))
    return out


def can(caps: list[Capability], key: str) -> bool:
    return any(c.key == key and c.available for c in caps)

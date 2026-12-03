"""JSON logs with a scrubber. Names, emails, file contents and query strings never reach a log line."""

import logging
import re
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

SENSITIVE_KEYS = frozenset(
    {
        "first_name",
        "last_name",
        "full_name",
        "name",
        "email",
        "company",
        "position",
        "profile_url",
        "password",
        "token",
        "cookie",
        "authorization",
        "content",
        "body",
        "row",
        "value",
        "q",
        "filename",
    }
)
REDACTED = "[redacted]"
_EMAIL = re.compile(r"[^\s@;,|<>()\"']+@[^\s@;,|<>()\"']+\.[A-Za-z]{2,}")


def scrub_value(key: str, value: Any) -> Any:
    if key.lower() in SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, str):
        return _EMAIL.sub(REDACTED, value)
    if isinstance(value, dict):
        return {k: scrub_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [scrub_value(key, v) for v in value]
    return value


def _scrub(_: Any, __: str, event_dict: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    return {k: scrub_value(k, v) for k, v in event_dict.items()}


class RedactQueryString(logging.Filter):
    """Uvicorn's access log prints the full URL; a search puts a person's name in it."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (args[0], args[1], args[2].split("?", 1)[0] + "?" + REDACTED, args[3], args[4])
        return True


def configure_logging(level: int = logging.INFO) -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactQueryString) for f in access.filters):
        access.addFilter(RedactQueryString())
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _scrub,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    return structlog.get_logger(name)

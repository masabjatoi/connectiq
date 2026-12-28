"""Rules a message to a founder must pass before it's offered as a draft. Pure text checks.

They catch the generic openings, job requests and call requests that make a message worthless, whoever wrote it.
A model's message that breaks one is thrown away; yours is only marked, because it's your message.
"""

import re

MAX_NOTE = 300  # LinkedIn's limit for the note on an invitation
MAX_MESSAGE = 900

_RULES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.I), why)
    for pattern, why in (
        (
            r"\bi(?:'m| am) an? (?:\w+ ){0,3}(?:ai|ml|software|python|machine learning)[\w\s/-]*(?:engineer|developer)\b",
            "Introduces you by job title instead of starting from them.",
        ),
        (
            r"\b(?:job|jobs|vacanc\w+|hiring for|open (?:role|position)s?|internship|employment|my (?:cv|resume))\b",
            "Reads like a job request.",
        ),
        (r"\blooking for (?:\w+ ){0,3}(?:opportunit\w+|work|role|position|job)", "Asks for an opportunity."),
        (
            r"\b(?:came across|saw|visited|found|love|loved) your (?:\w+ )?profile\b",
            "Starts with a generic line about their profile.",
        ),
        (
            r"\b(?:would love|love|like|want) to connect\b|\blearn from you\b|\bpick your brain\b",
            "Uses a generic networking line.",
        ),
        (
            r"\b(?:quick|short|brief|15|20|30)[\s-]*(?:minute|min|mins)?\s*(?:call|chat|meeting|zoom)\b|\b(?:hop|jump|get) on a call\b"
            r"|\bschedule a (?:call|meeting)\b|\bbook a (?:call|slot|time)\b",
            "Asks for a call or a meeting.",
        ),
        (
            r"\bsorry (?:to|for)\b|\bi hope this (?:message )?finds you\b|\bhope you(?:'re| are) (?:doing )?well\b|\bno worries if\b",
            "Has filler or an apology.",
        ),
        (
            r"\b(?:impressive|inspiring|amazing|incredible) (?:work|journey|profile|background)\b"
            r"|\b(?:intrigued|fascinated|impressed|inspired|excited) by\b",
            "Gives generic praise.",
        ),
        (
            r"\b(?:ai|we|i) (?:could|can|might|would) (?:\w+ ){0,2}(?:help|scale|boost|transform|streamline|supercharge|enhance)\b",
            "Promises to help instead of naming something specific.",
        ),
        (r"\[[^\]\n]{1,80}\]", "Still has a part in [brackets] to fill in."),
    )
)


def problems(text: str | None, *, limit: int | None = None) -> list[str]:
    if not text or not text.strip():
        return []
    plain = text.replace("\u2019", "'")  # a curly apostrophe must not hide "I'm an AI engineer"
    out = [why for pattern, why in _RULES if pattern.search(plain)]
    if limit is not None and len(text) > limit:
        out.append(f"Is longer than {limit} characters.")
    return out

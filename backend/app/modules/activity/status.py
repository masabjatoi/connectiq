"""One status vocabulary for everything you work on: activities, outreach and opportunities.

Planned, In progress, Waiting for response, Follow-up due, Completed, Rejected, Archived. Activities store all but
"follow-up due"; outreach and opportunities keep their own, more detailed statuses and are mapped here, never copied,
so the two can't disagree.
"""

from datetime import date

from app.modules.activity.models import Activity
from app.modules.career.models import CLOSED as OPPORTUNITY_CLOSED
from app.modules.career.models import Opportunity
from app.modules.outreach.models import Outreach

UNIFIED: tuple[tuple[str, str], ...] = (
    ("planned", "Planned"),
    ("in_progress", "In progress"),
    ("waiting", "Waiting for response"),
    ("follow_up_due", "Follow-up due"),
    ("completed", "Completed"),
    ("rejected", "Rejected"),
    ("archived", "Archived"),
)
UNIFIED_KEYS = tuple(k for k, _ in UNIFIED)
UNIFIED_LABELS = dict(UNIFIED)
UNIFIED_OPEN = ("planned", "in_progress", "waiting", "follow_up_due")

_OUTREACH = {
    "not_contacted": "planned",
    "researching": "planned",
    "draft_ready": "planned",
    "awaiting_approval": "planned",
    "contacted": "waiting",
    "awaiting_response": "waiting",
    "follow_up_due": "follow_up_due",
    "replied": "in_progress",
    "interested": "in_progress",
    "meeting_scheduled": "in_progress",
    "opportunity_identified": "in_progress",
    "not_interested": "rejected",
    "closed": "completed",
    "do_not_contact": "archived",
}

_OPPORTUNITY = {
    "saved": "planned",
    "interested": "planned",
    "preparing": "planned",
    "applied": "waiting",
    "interviewing": "in_progress",
    "offer": "in_progress",
    "accepted": "completed",
    "rejected": "rejected",
    "withdrawn": "archived",
    "archived": "archived",
}


def activity_status(a: Activity, today: date) -> str:
    if (
        a.status in ("planned", "in_progress", "waiting")
        and a.follow_up_on is not None
        and a.follow_up_on <= today
    ):
        return "follow_up_due"
    return a.status


def outreach_status(o: Outreach, today: date) -> str:
    if (
        o.status in ("contacted", "awaiting_response")
        and o.next_follow_up_on
        and o.next_follow_up_on <= today
    ):
        return "follow_up_due"
    return _OUTREACH.get(o.status, "in_progress")


def opportunity_status(o: Opportunity, today: date) -> str:
    if o.status not in OPPORTUNITY_CLOSED and o.next_action_on is not None and o.next_action_on <= today:
        return "follow_up_due"
    return _OPPORTUNITY.get(o.status, "in_progress")


def outreach_keys(unified: str) -> tuple[str, ...]:
    """The outreach statuses that map to a unified status (follow-up due also depends on the date)."""
    if unified == "follow_up_due":
        return ("contacted", "awaiting_response", "follow_up_due")
    return tuple(k for k, v in _OUTREACH.items() if v == unified)


def opportunity_keys(unified: str) -> tuple[str, ...]:
    if unified == "follow_up_due":
        return tuple(k for k in _OPPORTUNITY if k not in OPPORTUNITY_CLOSED)
    return tuple(k for k, v in _OPPORTUNITY.items() if v == unified)

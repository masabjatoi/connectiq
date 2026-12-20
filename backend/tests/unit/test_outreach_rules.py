"""Phase 9 rules that need no database: follow-up schedule, templates, statuses, next step."""

from datetime import UTC, date, datetime

from app.modules.contacts.models import Contact
from app.modules.outreach import templates
from app.modules.outreach.models import PURPOSE_KEYS, Outreach
from app.modules.outreach.service import PLACEHOLDER, effective_status, next_step, schedule

TODAY = date(2026, 12, 19)


def _o(**kw: object) -> Outreach:
    base: dict[str, object] = {"status": "awaiting_response", "follow_up_count": 0, "next_follow_up_on": None}
    base.update(kw)
    return Outreach(**base)


def test_schedule_backs_off() -> None:
    sent = date(2026, 12, 1)
    assert [schedule(sent, n) for n in range(4)] == [
        date(2026, 12, 6),
        date(2026, 12, 8),
        date(2026, 12, 15),
        date(2026, 12, 15),
    ]


def test_follow_up_due_is_computed_not_stored() -> None:
    assert effective_status(_o(next_follow_up_on=TODAY), TODAY) == "follow_up_due"
    assert effective_status(_o(next_follow_up_on=date(2026, 12, 20)), TODAY) == "awaiting_response"
    # A finished or replied outreach is never "due".
    assert effective_status(_o(status="replied", next_follow_up_on=TODAY), TODAY) == "replied"


def test_next_step_suggests_closing_after_two_follow_ups() -> None:
    assert next_step(_o(next_follow_up_on=TODAY), TODAY, False).startswith("Send follow-up 1")
    assert "consider closing" in next_step(_o(next_follow_up_on=TODAY, follow_up_count=2), TODAY, False)
    assert next_step(_o(status="do_not_contact"), TODAY, False) == "Don't contact this person."


def test_templates_use_only_known_facts_and_leave_placeholders() -> None:
    known = Contact(first_name="Ada", full_name="Ada Lovelace", position="CTO", company_name="Acme")
    unknown = Contact(full_name=None)
    for purpose in PURPOSE_KEYS:
        body = templates.first_message(purpose, known)
        assert body.startswith("Hi Ada,") and PLACEHOLDER.search(body), purpose
        blank = templates.first_message(purpose, unknown)
        assert blank.startswith("Hi there,") and "None" not in blank, purpose
    follow = templates.follow_up("job", known, datetime(2026, 12, 3, tzinfo=UTC), 1)
    assert "December 3" in follow and PLACEHOLDER.search(follow)
    assert "One last note" in templates.follow_up("job", known, None, 2)

"""Outreach rules that need no database: no automatic follow-ups, templates, statuses, next step."""

from datetime import UTC, date, datetime

from app.modules.contacts.models import Contact
from app.modules.outreach import templates
from app.modules.outreach.models import PURPOSE_KEYS, Outreach
from app.modules.outreach.service import PLACEHOLDER, effective_status, next_step, unanswered

TODAY = date(2026, 12, 19)
SENT = datetime(2026, 12, 1, tzinfo=UTC)


def _o(**kw: object) -> Outreach:
    base: dict[str, object] = {"status": "awaiting_response", "follow_up_count": 0, "next_follow_up_on": None}
    base.update(kw)
    return Outreach(**base)


def test_unanswered_means_you_wrote_last() -> None:
    assert not unanswered(_o())
    assert unanswered(_o(last_contacted_at=SENT))
    assert not unanswered(_o(last_contacted_at=SENT, last_response_at=datetime(2026, 12, 2, tzinfo=UTC)))
    assert unanswered(_o(last_contacted_at=SENT, last_response_at=datetime(2026, 11, 2, tzinfo=UTC)))


def test_due_is_computed_not_stored() -> None:
    assert effective_status(_o(next_follow_up_on=TODAY), TODAY) == "follow_up_due"
    assert effective_status(_o(next_follow_up_on=date(2026, 12, 20)), TODAY) == "awaiting_response"
    # A finished or replied outreach is never "due".
    assert effective_status(_o(status="replied", next_follow_up_on=TODAY), TODAY) == "replied"


def test_next_step_never_suggests_a_nudge() -> None:
    assert next_step(_o(last_contacted_at=SENT), TODAY, False).startswith("Nothing to do")
    due = _o(next_follow_up_on=TODAY, follow_up_reason="They asked for my CV in December")
    assert next_step(due, TODAY, False) == "You planned to write again: They asked for my CV in December"
    later = _o(next_follow_up_on=date(2026, 12, 30), follow_up_reason="Their role opens")
    assert next_step(later, TODAY, False) == "You plan to write again on 2026-12-30: Their role opens"
    assert next_step(_o(status="do_not_contact"), TODAY, False) == "Don't contact this person."


def test_templates_use_only_known_facts_and_leave_placeholders() -> None:
    known = Contact(first_name="Ada", full_name="Ada Lovelace", position="CTO", company_name="Acme")
    unknown = Contact(full_name=None)
    for purpose in PURPOSE_KEYS:
        body = templates.first_message(purpose, known)
        assert body.startswith("Hi Ada,") and PLACEHOLDER.search(body), purpose
        assert "?" in body, purpose
        lowered = body.lower()
        for ask in ("short chat", "quick chat", "call?", "20-minute", "catch-up", "following up", "sorry"):
            assert ask not in lowered, (purpose, ask)
        blank = templates.first_message(purpose, unknown)
        assert blank.startswith("Hi there,") and "None" not in blank, purpose
    again = templates.write_again(known, "The role you mentioned is open now.")
    assert "The role you mentioned is open now." in again and PLACEHOLDER.search(again)
    assert PLACEHOLDER.search(templates.answer(known))

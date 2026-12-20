"""Starting points for messages, filled only with what is known about the person.

Anything ConnectIQ can't know (who you are, what exactly you're asking) is left in [square brackets]; a draft can't be
approved until those are replaced, so a generic template never goes out by accident.
"""

from datetime import datetime

from app.modules.contacts.models import Contact


def _first(c: Contact) -> str:
    return (c.first_name or (c.full_name or "").split(" ")[0] or "there").strip() or "there"


def _at(c: Contact) -> str:
    return f" at {c.company_name}" if c.company_name else ""


def first_message(purpose: str, c: Contact) -> str:
    hi = f"Hi {_first(c)},"
    role = f"your work as {c.position}{_at(c)}" if c.position else f"your work{_at(c)}"
    bodies = {
        "job": (
            f"{hi}\n\nI came across {role}. I'm [one line about you: your role and strongest skill], and I'm looking "
            f"for [the kind of role you want]. Would you be open to a short chat, or could you point me to the right "
            f"person{_at(c)}?\n\nThank you,\n[your name]"
        ),
        "referral": (
            f"{hi}\n\nI'm applying for [role and link]{_at(c)} and I'd value your perspective on the team. "
            f"I'm [one line about you]. If it seems like a fit, would you consider referring me?\n\n"
            f"Thank you either way,\n[your name]"
        ),
        "freelance": (
            f"{hi}\n\nI noticed {role}. I help teams with [what you offer], most recently [a short, real example]. "
            f"If you ever need help with [their likely need], I'd be glad to talk.\n\nBest,\n[your name]"
        ),
        "consulting": (
            f"{hi}\n\nI work with [kind of company] on [problem you solve]. Given {role}, I thought it might be worth a "
            f"short conversation about [specific topic]. Would [day or time] work?\n\nBest,\n[your name]"
        ),
        "collaboration": (
            f"{hi}\n\nI've been following {role}. I'm building [what you're building] and I'm looking for people to "
            f"[collaborate on what]. Would you be open to a 20-minute call?\n\nBest,\n[your name]"
        ),
        "networking": (
            f"{hi}\n\nIt's been a while since we connected. I'm now [what you're doing], and I'd love to hear what "
            f"you're working on{_at(c)}. Open to a quick catch-up?\n\nBest,\n[your name]"
        ),
        "follow_up": f"{hi}\n\n[Why you're getting back in touch.]\n\nBest,\n[your name]",
    }
    return bodies.get(purpose, f"{hi}\n\n[Your message.]\n\nBest,\n[your name]")


def follow_up(purpose: str, c: Contact, last_sent: datetime | None, n: int) -> str:
    when = f" from {last_sent:%B} {last_sent.day}" if last_sent else ""
    if n >= 2:
        return (
            f"Hi {_first(c)},\n\nOne last note on my message{when}. I understand if the timing isn't right; "
            f"[one line restating your ask]. Thanks for reading.\n\n[your name]"
        )
    return (
        f"Hi {_first(c)},\n\nJust following up on my message{when}. [One line restating your ask, or something new "
        f"since then.] Happy to keep it short.\n\nThanks,\n[your name]"
    )

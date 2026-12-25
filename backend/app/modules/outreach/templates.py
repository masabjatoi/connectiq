"""Starting points for messages, filled only with what is known about the person.

Anything ConnectIQ can't know (who you are, what exactly you're asking) is left in [square brackets]; a draft can't be
approved until those are replaced, so a generic template never goes out by accident. Every template ends with one
question they can answer in the chat: none asks for a call or a meeting.
"""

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
            f"for [the kind of role you want]. [One specific question they can answer here, about the team or the "
            f"role]?\n\nThank you,\n[your name]"
        ),
        "referral": (
            f"{hi}\n\nI'm applying for [role and link]{_at(c)} and I'd value your perspective on the team. "
            f"I'm [one line about you]. If it seems like a fit, would you consider referring me?\n\n"
            f"Thank you either way,\n[your name]"
        ),
        "freelance": (
            f"{hi}\n\nI noticed {role}. I help teams with [what you offer], most recently [a short, real example]. "
            f"Is [their likely need] something you handle in-house today?\n\nBest,\n[your name]"
        ),
        "consulting": (
            f"{hi}\n\nI work with [kind of company] on [problem you solve]. Given {role}, I'm curious: "
            f"[one specific question about that problem]?\n\nBest,\n[your name]"
        ),
        "collaboration": (
            f"{hi}\n\nI've been following {role}. I'm building [what you're building] and I'm looking for people to "
            f"[collaborate on what]. [One specific question about their work]?\n\nBest,\n[your name]"
        ),
        "networking": (
            f"{hi}\n\nIt's been a while since we connected. I'm now [what you're doing], and I'm curious what "
            f"you're working on{_at(c)}. [One specific question]?\n\nBest,\n[your name]"
        ),
        "follow_up": (
            f"{hi}\n\n[What you're writing about.] [One specific question they can answer here]?\n\n"
            f"Best,\n[your name]"
        ),
    }
    return bodies.get(
        purpose, f"{hi}\n\n[Your message.] [One question they can answer here]?\n\nBest,\n[your name]"
    )


def write_again(c: Contact, reason: str) -> str:
    """They haven't answered, and you have a reason to write once more: the reason is the message."""
    return f"Hi {_first(c)},\n\n{reason.strip()}\n\n[One question they can answer here]?\n\n[your name]"


def answer(c: Contact) -> str:
    """They wrote back: it's your turn."""
    return f"Hi {_first(c)},\n\n[Your answer.]\n\n[your name]"

"""Send plain-text email through any SMTP server. Off until SMTP_HOST and EMAIL_FROM are set."""

import smtplib
import ssl
from email import policy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.config import get_settings

# A link is longer than the usual 78 characters; this keeps it on one line, as plain text, in every mail program.
_POLICY = policy.SMTP.clone(max_line_length=300)


class EmailError(Exception):
    """The mail server didn't take the message. `temporary` says whether trying again can help."""

    def __init__(self, reason: str, *, temporary: bool) -> None:
        super().__init__(reason)
        self.reason = reason  # an error type or SMTP code, never an address or the message
        self.temporary = temporary


def configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.email_from)


def _connect() -> smtplib.SMTP:
    s = get_settings()
    host = s.smtp_host or ""
    if s.smtp_security == "tls":
        return smtplib.SMTP_SSL(
            host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=ssl.create_default_context()
        )
    server = smtplib.SMTP(host, s.smtp_port, timeout=s.smtp_timeout_seconds)
    if s.smtp_security == "starttls":
        server.starttls(context=ssl.create_default_context())
    return server


def send(to: str, subject: str, text: str) -> None:
    if not configured():
        raise EmailError("not_configured", temporary=False)
    s = get_settings()
    message = EmailMessage(_POLICY)
    message["From"] = s.email_from
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=(s.email_from or "").rpartition("@")[2].strip("> ") or None)
    message.set_content(text)
    try:
        with _connect() as server:
            if s.smtp_username and s.smtp_password:
                server.login(s.smtp_username, s.smtp_password.get_secret_value())
            server.send_message(message)
    except smtplib.SMTPRecipientsRefused as exc:
        codes = [code for code, _ in exc.recipients.values()]
        raise EmailError(
            f"recipient_refused_{codes[0] if codes else 0}", temporary=all(400 <= c < 500 for c in codes)
        ) from None
    except smtplib.SMTPResponseException as exc:
        raise EmailError(f"smtp_{exc.smtp_code}", temporary=400 <= exc.smtp_code < 500) from None
    except ssl.SSLCertVerificationError:
        raise EmailError("certificate", temporary=False) from None
    except smtplib.SMTPNotSupportedError:
        raise EmailError("not_supported", temporary=False) from None
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailError(type(exc).__name__, temporary=True) from None

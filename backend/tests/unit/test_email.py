"""Sending email, against a small SMTP server that keeps what it is given."""

import socketserver
import threading
from collections.abc import Callable, Iterator

import pytest

from app.core import email


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    answer_to_rcpt = b"250 ok"

    def __init__(self) -> None:
        self.mails: list[str] = []
        super().__init__(("127.0.0.1", 0), _Handler)


class _Handler(socketserver.StreamRequestHandler):
    server: _Server

    def handle(self) -> None:
        self.wfile.write(b"220 test\r\n")
        while line := self.rfile.readline():
            word = line.split(b" ")[0].strip().upper()
            if word == b"DATA":
                self.wfile.write(b"354 go\r\n")
                body = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    body += part
                self.server.mails.append(body.decode())
                self.wfile.write(b"250 kept\r\n")
            elif word == b"RCPT":
                self.wfile.write(self.server.answer_to_rcpt + b"\r\n")
            elif word == b"QUIT":
                self.wfile.write(b"221 bye\r\n")
                return
            else:
                self.wfile.write(b"250 ok\r\n")


@pytest.fixture
def smtp(settings_override: Callable[..., None]) -> Iterator[_Server]:
    with _Server() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        settings_override(
            smtp_host="127.0.0.1",
            smtp_port=server.server_address[1],
            smtp_security="none",
            email_from="ConnectIQ <hello@example.com>",
        )
        yield server
        server.shutdown()


def test_a_message_reaches_the_server(smtp: _Server) -> None:
    link = "https://crm.example/verify-email#token=" + "abc_-123" * 12  # longer than a usual line
    email.send("ada@example.com", "Hello", f"Open {link}\n")
    (mail,) = smtp.mails
    assert "To: ada@example.com" in mail and "From: ConnectIQ <hello@example.com>" in mail
    assert link in mail  # whole, not split over lines


@pytest.mark.parametrize(("answer", "temporary"), [(b"450 later", True), (b"550 no such user", False)])
def test_a_refusal_says_whether_to_try_again(smtp: _Server, answer: bytes, temporary: bool) -> None:
    smtp.answer_to_rcpt = answer
    with pytest.raises(email.EmailError) as failed:
        email.send("ada@example.com", "Hello", "Hi")
    assert failed.value.temporary is temporary
    assert "ada" not in failed.value.reason


def test_a_server_that_is_down_is_temporary(settings_override: Callable[..., None]) -> None:
    settings_override(smtp_host="127.0.0.1", smtp_port=1, smtp_security="none", email_from="a@example.com")
    with pytest.raises(email.EmailError) as failed:
        email.send("ada@example.com", "Hello", "Hi")
    assert failed.value.temporary is True


def test_nothing_is_sent_until_it_is_set_up(settings_override: Callable[..., None]) -> None:
    settings_override(smtp_host=None, email_from=None)
    assert email.configured() is False
    with pytest.raises(email.EmailError):
        email.send("ada@example.com", "Hello", "Hi")

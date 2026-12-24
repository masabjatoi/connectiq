"""Reading a collected LinkedIn post, and which pictures are accepted. Made-up posts only."""

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from app.modules.enrichment import saved_posts
from app.modules.enrichment.saved_posts import download, image_type, is_hiring, parse

URL = "https://www.linkedin.com/feed/update/urn:li:activity:7212345678901234567"
PIC = "https://media.licdn.com/dms/image/v2/a/0/1"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


def _record(**kw: Any) -> dict[str, Any]:
    return {"input": {"url": URL}, "user_name": "Ann Author", "post_text": "Hello\r\nworld", **kw}


def test_a_full_post() -> None:
    p = parse(
        _record(
            user_title="Founder",
            num_likes=12,
            num_comments=0,
            author_profile_pic=PIC,
            images=[
                PIC + "1",
                PIC + "1",
                "https://static.licdn.com/placeholder",
                "https://evil.example/x.png",
            ],
            external_link_data=[
                {
                    "post_external_url": "https://jobs.example/1",
                    "post_external_title": "A job",
                    "post_external_image": PIC,
                }
            ],
            repost={"repost_text": "Original words", "repost_user_name": "Rob"},
            top_visible_comments=[{"comment": "private to others"}],
        )
    )
    assert p is not None and p.key == "linkedin-post:7212345678901234567" and not p.failed
    assert p.text == "Hello\nworld" and p.author == "Ann Author"
    assert p.details["likes"] == 12 and p.details["comments"] == 0
    assert p.details["link"] == {"url": "https://jobs.example/1", "title": "A job"}
    assert p.details["repost"]["text"] == "Original words"
    assert "private to others" not in str(p)
    # Only LinkedIn's own image host, each picture once; its placeholder comes from another host.
    assert p.pictures == [("avatar", 0, PIC), ("image", 0, PIC + "1"), ("link", 0, PIC)]


def test_a_shortened_post_says_so() -> None:
    p = parse({"input": {"url": URL}, "title": "We are hiring | Ann Author", "post_text": None})
    assert p is not None and p.text == "We are hiring" and p.author == "Ann Author"
    assert p.details["partial"] is True and p.details["hiring"] is True


def test_failed_and_unmatched_records() -> None:
    gone = parse({"input": {"url": URL}, "error": "Page not found", "error_code": "dead_page"})
    assert gone is not None and gone.failed
    empty = parse({"input": {"url": URL}})
    assert empty is not None and empty.failed
    assert parse({"input": {"url": "https://example.com/"}}) is None


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "http://media.licdn.com/x", "https://media.licdn.com.evil.example/x"]
)
def test_unsafe_addresses_are_dropped(url: str) -> None:
    p = parse(_record(author_profile_pic=url, use_url=url if url.startswith("java") else None))
    assert p is not None and p.pictures == [] and "author_url" not in p.details


def test_hiring_words() -> None:
    assert is_hiring("We're hiring an AI Engineer")
    assert is_hiring(
        "\U0001d5d4\U0001d5fd\U0001d5fd\U0001d5f9\U0001d606 \U0001d5fb\U0001d5fc\U0001d604"
    )  # bold "Apply now"
    assert is_hiring(None, "Send your CV to us")
    assert not is_hiring("Ten lessons about vector databases", None)


def test_picture_types_come_from_the_bytes() -> None:
    assert image_type(PNG) == "image/png"
    assert image_type(b"RIFF1234WEBPxx") == "image/webp"
    assert image_type(b"<svg onload=alert(1)>") is None and image_type(b"") is None


class _Server(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - name set by http.server
        body = {"/png": PNG, "/svg": b"<svg/>", "/big": PNG + b"0" * 5000}.get(self.path, b"")
        self.send_response(302 if self.path == "/moved" else 200)
        if self.path == "/moved":
            self.send_header("Location", "/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    httpd = HTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_download_limits(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert download(f"{server}/png") == ("image/png", PNG)
    assert download(f"{server}/svg") is None
    assert download(f"{server}/moved") is None  # a redirect is never followed
    monkeypatch.setattr(saved_posts, "MAX_IMAGE_BYTES", 1000)
    assert download(f"{server}/big") is None
    assert download("http://127.0.0.1:1/x") is None

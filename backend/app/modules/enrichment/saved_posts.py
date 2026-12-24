"""What your saved LinkedIn posts say: text, author, pictures and link, so Saved reads like LinkedIn's own page.

LinkedIn's export holds only the links. A run sends those links, and nothing else, to Bright Data, which collects the
public posts logged out; the pictures are downloaded once and kept in the database. Comments and anything about the
people who reacted are not kept. A post LinkedIn doesn't show publicly is marked `unavailable` and keeps its link.

Runs work like profile lookups: one step per worker task, with progress saved after every step.
"""

import re
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import ConflictError, UnprocessableError
from app.core.logging import get_logger
from app.core.tasks import enqueue_after_commit
from app.db.base import uuid7
from app.db.session import unit_of_work
from app.modules.career.models import SavedItem, SavedMedia
from app.modules.career.service import external_key
from app.modules.enrichment.brightdata import ProfileSource, ProviderError, get_source
from app.modules.enrichment.models import EnrichmentRun
from app.modules.enrichment.profiles import ACTIVE, MAX_WAITS, _finish, _set_summary
from app.modules.enrichment.service import busy_run
from app.modules.usage import service as usage

log = get_logger(__name__)
KIND = "saved_posts"
TASK = "enrichment.saved_posts"
BATCH = 50
MAX_ITEMS = 1000
MAX_IMAGES = 6
MAX_IMAGE_BYTES = 4_000_000
IMAGE_HOST = "media.licdn.com"  # the only host pictures are fetched from; also skips LinkedIn's placeholders
# A post offering work, in the words such posts use.
HIRING = re.compile(
    r"\b(hiring|vacanc(y|ies)|job (title|opening|alert|description)|remote ?job|apply (now|here|at|via)|open positions?"
    r"|(send|share|drop|submit) (me |us )?(your|a) (cv|resume|résumé|portfolio)|looking for an? [^.\n]{0,60}"
    r"(engineer|developer|designer|specialist|intern|freelancer))\b",
    re.I,
)
SIGNATURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF8", "image/gif"))


def _now() -> datetime:
    return datetime.now(UTC)


def source() -> ProfileSource | None:
    return get_source(get_settings().brightdata_posts_dataset)


# --- Reading a record --------------------------------------------------------------------------------------------


@dataclass
class Post:
    key: str  # the saved item's external_key
    author: str | None
    text: str | None
    details: dict[str, Any]  # shown around the text; no text of anyone else but a reposted author
    pictures: list[tuple[str, int, str]] = field(default_factory=list)  # role, position, url
    failed: bool = False


def _text(value: Any, limit: int) -> str | None:
    s = value.replace("\r\n", "\n").replace("\x00", "").strip() if isinstance(value, str) else ""
    return s[:limit] or None


def _web(value: Any) -> str | None:
    url = _text(value, 2000)
    return url if url and urlsplit(url).scheme in ("http", "https") else None


def is_hiring(*texts: str | None) -> bool:
    # NFKC turns the bold and italic look-alike letters people use on LinkedIn into plain ones.
    return any(HIRING.search(unicodedata.normalize("NFKC", t)) for t in texts if t)


def _picture(value: Any) -> str | None:
    url = _web(value)
    if not url:
        return None
    parts = urlsplit(url)
    return url if parts.scheme == "https" and parts.hostname == IMAGE_HOST and parts.port is None else None


def _dict(value: Any) -> dict[str, Any]:
    if isinstance(value, list):
        value = value[0] if value else None
    return value if isinstance(value, dict) else {}


def _number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def parse(record: dict[str, Any]) -> Post | None:
    """One Bright Data record, or None if it can't be matched to a saved link."""
    asked = _dict(record.get("input")).get("url") or record.get("input_url") or record.get("url")
    key = external_key(asked if isinstance(asked, str) else None)
    if key is None:
        return None
    if record.get("error") or record.get("error_code"):
        return Post(key, None, None, {}, failed=True)
    title = _text(record.get("title"), 1000)
    author = _text(record.get("user_name"), 200)
    if title and " | " in title:  # "<start of the post> | <author>"
        start, _, name = title.rpartition(" | ")
        title, author = start.strip() or None, author or name.strip()[:200] or None
    full = _text(record.get("post_text"), 20_000)
    text = full or _text(record.get("headline"), 1000) or title
    if not (author or text):
        return Post(key, None, None, {}, failed=True)
    repost = _dict(record.get("repost"))
    repost_text = _text(repost.get("repost_text"), 20_000)
    link = _dict(record.get("external_link_data"))
    link_url = _web(link.get("post_external_url"))
    details = {
        "author_headline": _text(record.get("user_title"), 300),
        "author_url": _web(record.get("use_url")),
        "posted_at": _text(record.get("date_posted"), 40),
        "likes": _number(record.get("num_likes")),
        "comments": _number(record.get("num_comments")),
        "hiring": is_hiring(text, repost_text) or None,
        "partial": bool(text and not full) or None,  # LinkedIn showed only the start of it
        "link": {"url": link_url, "title": _text(link.get("post_external_title"), 300)} if link_url else None,
        "repost": {
            "author": _text(repost.get("repost_user_name"), 200),
            "text": repost_text,
            "url": _web(repost.get("repost_url")),
        }
        if repost_text
        else None,
    }
    pictures = [("avatar", 0, u)] if (u := _picture(record.get("author_profile_pic"))) else []
    images = record.get("images")
    urls = [u for i in (images if isinstance(images, list) else []) if (u := _picture(i))]
    pictures += [("image", n, u) for n, u in enumerate(list(dict.fromkeys(urls))[:MAX_IMAGES])]
    if link_url and (u := _picture(link.get("post_external_image"))):
        pictures.append(("link", 0, u))
    return Post(key, author, text, {k: v for k, v in details.items() if v is not None}, pictures)


# --- Pictures ----------------------------------------------------------------------------------------------------


def image_type(content: bytes) -> str | None:
    """What the bytes are, whatever the server called them. Only plain pictures are kept (no SVG, which can script)."""
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for magic, kind in SIGNATURES if content.startswith(magic)), None)


def download(url: str) -> tuple[str, bytes] | None:
    """One picture from LinkedIn's image host, or None. Never follows a redirect or reads more than the limit."""
    try:
        with httpx.stream("GET", url, timeout=15, follow_redirects=False) as r:
            if r.status_code != 200:
                return None
            content = b""
            for chunk in r.iter_bytes():
                content += chunk
                if len(content) > MAX_IMAGE_BYTES:
                    return None
    except httpx.HTTPError:
        return None
    kind = image_type(content)
    return (kind, content) if kind else None


# --- Saving ------------------------------------------------------------------------------------------------------


def save(db: Session, owner_id: uuid.UUID, posts: list[Post]) -> int:
    """Put collected posts on their saved items. Your own title, notes and author are never replaced."""
    by_key = {p.key: p for p in posts}
    items = db.scalars(
        select(SavedItem).where(SavedItem.owner_id == owner_id, SavedItem.external_key.in_(list(by_key)))
    ).all()
    wanted = [(it, p) for it in items if not (p := by_key[it.external_key or ""]).failed]
    urls = list({u for _, p in wanted for _, _, u in p.pictures})
    with ThreadPoolExecutor(max_workers=8) as pool:
        got = dict(zip(urls, pool.map(download, urls), strict=True))
    for it in items:
        p = by_key[it.external_key or ""]
        it.content_checked_at = _now()
        if p.failed:
            it.content_status = it.content_status or "unavailable"  # what was collected before stays
            continue
        it.content_status = "collected"
        it.body = p.text
        it.author = it.author or p.author
        it.data = {**(it.data or {}), "post": p.details | {"author": p.author}}
        pictures = [(role, n, found) for role, n, u in p.pictures if (found := got.get(u))]
        if pictures:
            db.execute(delete(SavedMedia).where(SavedMedia.item_id == it.id))
        for role, n, (kind, content) in pictures:
            db.add(
                SavedMedia(
                    owner_id=owner_id,
                    item_id=it.id,
                    role=role,
                    position=n,
                    content_type=kind,
                    content=content,
                )
            )
    return len(wanted)


# --- Runs --------------------------------------------------------------------------------------------------------


def _missing(owner_id: uuid.UUID) -> Any:
    return select(SavedItem.id).where(
        SavedItem.owner_id == owner_id,
        SavedItem.external_key.like("linkedin-post:%"),
        SavedItem.content_checked_at.is_(None),
    )


def status(db: Session, owner_id: uuid.UUID) -> dict[str, Any]:
    return {
        "missing": db.scalar(select(func.count()).select_from(_missing(owner_id).subquery())) or 0,
        "ready": source() is not None,
        "run_id": busy_run(db, owner_id, KIND),
    }


def start(db: Session, owner_id: uuid.UUID, item_id: uuid.UUID | None = None) -> EnrichmentRun:
    """Collect every saved post not looked up yet, newest first, or just one."""
    if source() is None:
        raise UnprocessableError(
            "saved_posts.not_set_up", "This needs a Bright Data API key (BRIGHTDATA_API_KEY in .env)."
        )
    if (busy := busy_run(db, owner_id, KIND)) is not None:
        raise ConflictError(
            "saved_posts.busy", "Your saved posts are already being filled in.", details={"run_id": str(busy)}
        )
    q = _missing(owner_id)
    if item_id is not None:
        q = q.where(SavedItem.id == item_id)
    ids = list(db.scalars(q.order_by(SavedItem.saved_at.desc().nulls_last(), SavedItem.id).limit(MAX_ITEMS)))
    if not ids:
        raise UnprocessableError("saved_posts.nothing", "Every saved post has been looked up already.")
    run = EnrichmentRun(
        id=uuid7(), owner_id=owner_id, kind=KIND, item_ids=[str(i) for i in ids], total=len(ids), summary={}
    )
    db.add(run)
    db.flush()
    enqueue_after_commit(db, TASK, (str(run.id),))
    return run


def start_for_new(db: Session, owner_id: uuid.UUID, item: SavedItem) -> None:
    """You just saved a post: fill it in straight away when that's possible. Saving never fails because of it."""
    if source() is None or not (item.external_key or "").startswith("linkedin-post:"):
        return
    # Refused when a run is going, or it was looked up before: the Saved page offers the rest.
    with suppress(ConflictError, UnprocessableError):
        start(db, owner_id, item.id)


def step(run_id: uuid.UUID) -> float | None:
    """Do the run's next step. Returns seconds to wait before the next step, or None when the run is over."""
    poll = get_settings().brightdata_poll_seconds
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is None or run.kind != KIND or run.status not in ACTIVE:
            return None
        if run.status == "queued":
            run.status, run.started_at = "processing", _now()
        summary = dict(run.summary or {})
        batch = [uuid.UUID(i) for i in run.item_ids[run.processed : run.processed + BATCH]]
        if not batch:
            run.status, run.finished_at = "completed", _now()
            return None
        owner_id = run.owner_id
        found = db.scalars(
            select(SavedItem.url).where(SavedItem.id.in_(batch), SavedItem.owner_id == owner_id)
        )
        links = [u for u in found if u]
    snapshot, waits = summary.get("snapshot_id"), int(summary.get("waits", 0))
    provider = source()
    if provider is None:
        _finish(run_id, "failed", "saved_posts.not_set_up", "The Bright Data API key is no longer set up.")
        return None
    records: list[dict[str, Any]] | None = []
    try:
        if links and not snapshot:
            _set_summary(run_id, snapshot_id=provider.trigger(links))
            return poll
        if snapshot:
            state = provider.progress(str(snapshot))
            if state not in ("ready", "failed", "canceled"):
                return poll
            if state == "ready" and (records := provider.download(str(snapshot))) is None:
                return poll
    except ProviderError as exc:
        if exc.retry_after is not None and waits < MAX_WAITS:
            _set_summary(run_id, waits=waits + 1)
            return exc.retry_after
        log.warning("saved_posts.stopped", run_id=str(run_id), code=exc.code)
        _finish(run_id, "stopped", exc.code, exc.message)
        return None
    posts = [p for p in (parse(r) for r in records or []) if p is not None]
    with unit_of_work() as db:
        run = db.get(EnrichmentRun, run_id, with_for_update=True)
        if run is None or run.status not in ACTIVE:
            return None
        saved = save(db, owner_id, posts)
        if records:  # posts left out of the answer were looked up too: asking again would only cost again
            db.execute(
                update(SavedItem)
                .where(SavedItem.id.in_(batch), SavedItem.content_checked_at.is_(None))
                .values(content_checked_at=_now(), content_status="unavailable")
            )
        run.processed += len(batch)
        run.updated += saved
        run.unknown += len(batch) - saved
        run.summary = {k: v for k, v in summary.items() if k != "snapshot_id"}
        if run.processed >= run.total:
            run.status, run.finished_at = "completed", _now()
    for p in posts:
        if not p.failed:
            usage.record(owner_id, "enrichment", "post", provider.name)
    return 0

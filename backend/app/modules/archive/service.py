"""LinkedIn archive import: preview, apply, re-match after a newer connections import, and the review queue.

Linking rule: a participant or invitation is linked to a contact automatically only by an exact (normalized) profile
URL. Anyone else goes to the review queue, where a same-name contact may be offered as a suggestion; the user decides.
Applying is idempotent: conversations, messages and invitations carry a fingerprint unique per owner.
"""

import hashlib
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError, not_found
from app.core.logging import get_logger
from app.db.base import uuid7
from app.modules.archive import plan as planner
from app.modules.archive import reader
from app.modules.archive.models import (
    ArchiveFile,
    ArchiveImport,
    Conversation,
    ConversationParticipant,
    Invitation,
    MatchReview,
    Message,
)
from app.modules.audit import service as audit
from app.modules.career import archive_import as career_import
from app.modules.connections.models import Connection
from app.modules.contacts import resolve, sync
from app.modules.contacts.models import Contact, ImportBatch
from app.modules.uploads.models import Upload

log = get_logger(__name__)
_CHUNK = 1000


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- lookups


def _contacts_by_key(db: Session, owner_id: uuid.UUID, keys: set[str]) -> dict[str, uuid.UUID]:
    found: dict[str, uuid.UUID] = {}
    wanted = sorted(keys)
    for start in range(0, len(wanted), _CHUNK):
        rows = db.execute(
            select(Contact.profile_key, Contact.id).where(
                Contact.owner_id == owner_id, Contact.profile_key.in_(wanted[start : start + _CHUNK])
            )
        )
        found.update({k: i for k, i in rows if k})
    return found


def _contacts_by_name(
    db: Session, owner_id: uuid.UUID, names: set[str]
) -> dict[str, list[tuple[uuid.UUID, str]]]:
    """Contacts whose full name equals one of these (case- and space-insensitive). Suggestions only."""
    out: dict[str, list[tuple[uuid.UUID, str]]] = defaultdict(list)
    wanted = sorted(n for n in names if n)
    norm = func.lower(func.regexp_replace(func.trim(Contact.full_name), r"\s+", " ", "g"))
    for start in range(0, len(wanted), _CHUNK):
        for cid, full_name, n in db.execute(
            select(Contact.id, Contact.full_name, norm).where(
                Contact.owner_id == owner_id, norm.in_(wanted[start : start + _CHUNK])
            )
        ):
            out[n].append((cid, full_name))
    return out


def _existing_refs(db: Session, model: Any, owner_id: uuid.UUID, refs: list[str]) -> set[str]:
    found: set[str] = set()
    for start in range(0, len(refs), _CHUNK):
        found.update(
            db.scalars(
                select(model.source_ref).where(
                    model.owner_id == owner_id, model.source_ref.in_(refs[start : start + _CHUNK])
                )
            )
        )
    return found


# ---------------------------------------------------------------- parse once


class Parsed:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.messages = reader.parse_messages(files[reader.MESSAGES]) if reader.MESSAGES in files else []
        self.invitations = (
            reader.parse_invitations(files[reader.INVITATIONS]) if reader.INVITATIONS in files else []
        )
        self.connections = (
            reader.summarize_connections(files[reader.CONNECTIONS]) if reader.CONNECTIONS in files else None
        )
        self.connections_sha = (
            hashlib.sha256(files[reader.CONNECTIONS]).hexdigest() if reader.CONNECTIONS in files else None
        )
        self.later = {name: reader.count_rows(files[name]) for name in reader.LATER if name in files}
        self.applications = (
            reader.parse_job_applications(files[reader.JOB_APPLICATIONS])
            if reader.JOB_APPLICATIONS in files
            else []
        )
        self.saved_jobs = (
            reader.parse_saved_jobs(files[reader.SAVED_JOBS]) if reader.SAVED_JOBS in files else []
        )
        self.saved_items = (
            reader.parse_saved_items(files[reader.SAVED_ITEMS]) if reader.SAVED_ITEMS in files else []
        )
        self.owner_key = reader.detect_owner(self.messages, self.invitations)
        self.conversations = planner.conversations(self.messages, self.owner_key)


def _files(db: Session, imp: ArchiveImport) -> dict[str, bytes]:
    return {
        f.name: f.content
        for f in db.scalars(select(ArchiveFile).where(ArchiveFile.archive_import_id == imp.id))
    }


# ---------------------------------------------------------------- preview


def _preview(db: Session, owner_id: uuid.UUID, p: Parsed, members: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {"owner_detected": p.owner_key is not None}
    own = planner.owner_names(p.messages, p.owner_key)

    # Connections: compared with the contacts you already have.
    if p.connections is not None:
        s = p.connections
        already = db.scalar(
            select(Upload.id).where(Upload.owner_id == owner_id, Upload.sha256 == p.connections_sha)
        )
        known = _contacts_by_key(db, owner_id, set(s.keys))
        latest: dict[str, tuple[str | None, str | None, str | None]] = {}
        ids = list(known.values())
        for start in range(0, len(ids), _CHUNK):
            for key, pos, comp, email in db.execute(
                select(Contact.profile_key, Connection.position, Connection.company, Connection.email)
                .join(Connection, Connection.id == Contact.latest_connection_id)
                .where(Contact.id.in_(ids[start : start + _CHUNK]))
            ):
                if key:
                    latest[key] = (pos, comp, email)
        changed: Counter[str] = Counter()
        for key, values in s.keys.items():
            if key not in latest:
                continue
            pos, comp, email = latest[key]
            changed["position"] += (values["position"] or "") != (pos or "")
            changed["company"] += (values["company"] or "") != (comp or "")
            changed["email"] += (values["email"] or "") != (email or "")
        out["connections"] = {
            "rows": s.rows,
            "people": len(s.keys),
            "already_imported": already is not None,
            "new_contacts": len(s.keys) - len(known),
            "existing_contacts": len(known),
            "changed": dict(changed) if not already else {"position": 0, "company": 0, "email": 0},
            "rows_without_url": s.without_url,
            "duplicate_rows": s.duplicates,
            "missing": {"email": s.no_email, "company": s.no_company, "position": s.no_position},
        }

    # Messages: what is new, and who would be linked, reviewed or left out.
    if p.messages:
        refs = [m.source_ref for m in p.messages]
        existing_msgs = _existing_refs(db, Message, owner_id, refs)
        existing_convs = set(
            db.scalars(
                select(Conversation.external_id).where(
                    Conversation.owner_id == owner_id,
                    Conversation.external_id.in_([c.external_id for c in p.conversations]),
                )
            )
        )
        keys = {pt.key for c in p.conversations for pt in c.participants if pt.key}
        by_key = _contacts_by_key(db, owner_id, keys)
        names = {
            n
            for c in p.conversations
            for pt in c.participants
            if (not pt.key or pt.key not in by_key) and (n := reader.name_key(pt.name))
        }
        by_name = _contacts_by_name(db, owner_id, names)
        no_url_convs = sum(1 for c in p.conversations if not any(pt.key for pt in c.participants))
        unlinked = [pt for c in p.conversations for pt in c.participants if not (pt.key and pt.key in by_key)]
        dates = [m.sent_at for m in p.messages if m.sent_at]
        sent = sum(1 for m in p.messages if planner.direction(m, p.owner_key, own) == "outbound")
        out["messages"] = {
            "messages": len(p.messages),
            "new_messages": len(set(refs) - existing_msgs),
            "already_imported": len(set(refs) & existing_msgs),
            "conversations": len(p.conversations),
            "new_conversations": len(p.conversations) - len(existing_convs),
            "sent_by_you": sent,
            "received": len(p.messages) - sent,
            "first_at": min(dates).isoformat() if dates else None,
            "last_at": max(dates).isoformat() if dates else None,
            "group_conversations": sum(1 for c in p.conversations if len(c.participants) > 1),
            "people_with_url": len(keys),
            "matched_contacts": len(keys & set(by_key)),
            "not_connections": len(keys - set(by_key)),
            "conversations_without_url": no_url_convs,
            "to_review": len(unlinked),
            "name_suggestions": sum(
                1 for pt in unlinked if len(by_name.get(reader.name_key(pt.name) or "", [])) == 1
            ),
            "ambiguous_names": sum(
                1 for pt in unlinked if len(by_name.get(reader.name_key(pt.name) or "", [])) > 1
            ),
        }

    # Invitations.
    if p.invitations:
        refs = [i.source_ref for i in p.invitations]
        existing_inv = _existing_refs(db, Invitation, owner_id, refs)
        others = [planner.counterpart(i, p.owner_key) for i in p.invitations]
        by_key = _contacts_by_key(db, owner_id, {o.key for o in others if o.key})
        out["invitations"] = {
            "invitations": len(p.invitations),
            "new_invitations": len(set(refs) - existing_inv),
            "already_imported": len(set(refs) & existing_inv),
            "sent_by_you": sum(1 for i in p.invitations if i.direction == "outgoing"),
            "received": sum(1 for i in p.invitations if i.direction == "incoming"),
            "matched_contacts": sum(1 for o in others if o.key and o.key in by_key),
            "not_connections": sum(1 for o in others if not (o.key and o.key in by_key)),
            "with_note": sum(1 for i in p.invitations if i.message),
        }

    if p.applications or p.saved_jobs or p.saved_items:
        out["career"] = career_import.preview(db, owner_id, p.applications, p.saved_jobs, p.saved_items)

    out["later"] = [{"file": f, "rows": n, "what": reader.LATER[f]} for f, n in p.later.items()]
    used = {reader.CONNECTIONS, reader.MESSAGES, reader.INVITATIONS, *reader.CAREER, *reader.LATER}
    out["ignored_files"] = len([m for m in members if m not in used])
    return out


def upload(db: Session, owner_id: uuid.UUID, data: bytes, filename: str | None) -> tuple[ArchiveImport, bool]:
    """Read the archive and store a preview. Returns (import, created). Nothing else is written."""
    archive = reader.open_archive(data)
    parsed = Parsed(archive.files)
    if parsed.messages and parsed.owner_key is None:
        raise UnprocessableError(
            "archive.owner_unknown",
            "ConnectIQ can't tell which profile in this archive is yours, so it can't tell sent from received "
            "messages. Nothing was imported.",
        )
    existing = db.scalars(
        select(ArchiveImport).where(
            ArchiveImport.owner_id == owner_id, ArchiveImport.sha256 == archive.sha256
        )
    ).first()
    if existing is not None and existing.status == "applied":
        # Applied before ConnectIQ could read some of its files (job applications, saved posts): reopen it when it
        # has something new. Applying again skips everything already imported.
        preview = _preview(db, owner_id, parsed, archive.members)
        if not career_import.has_new(preview.get("career")):
            return existing, False
        existing.result = {"previous": existing.result}
        existing.status, existing.applied_at = "previewed", None
    elif existing is not None and existing.status != "discarded":
        if existing.status == "previewed":
            existing.preview = _preview(db, owner_id, parsed, archive.members)
        return existing, False
    imp = existing or ArchiveImport(id=uuid7(), owner_id=owner_id, sha256=archive.sha256)
    imp.filename = reader_display_name(filename)
    imp.size_bytes = len(data)
    imp.status, imp.discarded_at = "previewed", None
    imp.members = archive.members
    imp.owner_profile_key = parsed.owner_key
    imp.preview = _preview(db, owner_id, parsed, archive.members)
    if existing is None:
        db.add(imp)
    db.flush()
    for name, content in archive.files.items():
        db.merge(ArchiveFile(archive_import_id=imp.id, name=name, content=content))
    audit.record(db, owner_id, "archive.previewed", "archive_import", imp.id, {"size": len(data)})
    return imp, True  # new, or a discarded one previewed again


def reader_display_name(filename: str | None) -> str:
    from app.modules.uploads.reader import safe_display_name

    return safe_display_name(filename)


def get(db: Session, owner_id: uuid.UUID, import_id: uuid.UUID) -> ArchiveImport:
    imp = db.scalars(
        select(ArchiveImport).where(ArchiveImport.id == import_id, ArchiveImport.owner_id == owner_id)
    ).first()
    if imp is None:
        raise not_found()
    return imp


def list_imports(db: Session, owner_id: uuid.UUID) -> list[ArchiveImport]:
    return list(
        db.scalars(
            select(ArchiveImport)
            .where(ArchiveImport.owner_id == owner_id)
            .order_by(ArchiveImport.created_at.desc(), ArchiveImport.id.desc())
        )
    )


def discard(db: Session, owner_id: uuid.UUID, import_id: uuid.UUID) -> None:
    imp = get(db, owner_id, import_id)
    if imp.status == "applied":
        raise ConflictError("archive.applied", "This archive has been imported; it can't be discarded.")
    db.execute(delete(ArchiveFile).where(ArchiveFile.archive_import_id == imp.id))
    imp.status, imp.discarded_at = "discarded", _now()
    audit.record(db, owner_id, "archive.discarded", "archive_import", imp.id)


# ---------------------------------------------------------------- apply


def _batch(db: Session, owner_id: uuid.UUID, imp: ArchiveImport, kind: str, rows: int) -> ImportBatch:
    batch = ImportBatch(
        id=uuid7(),
        owner_id=owner_id,
        kind=kind,
        source_filename=imp.filename,
        uploaded_at=imp.created_at,
        status="applied",
        rows=rows,
        archive_import_id=imp.id,
    )
    db.add(batch)
    db.flush()
    return batch


def _review(
    db: Session,
    owner_id: uuid.UUID,
    imp_id: uuid.UUID | None,
    participant: ConversationParticipant,
    by_name: dict[str, list[tuple[uuid.UUID, str]]],
) -> None:
    candidates = [
        {"contact_id": str(cid), "full_name": full_name, "why": "same name"}
        for cid, full_name in by_name.get(reader.name_key(participant.name) or "", [])[:5]
    ]
    db.execute(
        insert(MatchReview)
        .values(
            id=uuid7(),
            owner_id=owner_id,
            archive_import_id=imp_id,
            kind="participant",
            subject_id=participant.id,
            reason="not_a_connection" if participant.profile_key else "no_profile_url",
            display_name=participant.name,
            profile_key=participant.profile_key,
            candidates=candidates,
        )
        .on_conflict_do_nothing(constraint="uq_match_reviews_subject")
    )


def apply(
    db: Session, owner_id: uuid.UUID, import_id: uuid.UUID, *, import_connections: bool
) -> ArchiveImport:
    imp = get(db, owner_id, import_id)
    if imp.status == "applied":
        return imp  # applying twice changes nothing
    if imp.status != "previewed":
        raise ConflictError("archive.discarded", "This archive was discarded. Upload it again to import it.")
    files = _files(db, imp)
    parsed = Parsed(files)
    own = planner.owner_names(parsed.messages, parsed.owner_key)
    result: dict[str, Any] = {}
    touched: set[uuid.UUID] = set()

    # Messages and conversations.
    if parsed.messages:
        batch = _batch(db, owner_id, imp, "messages", len(parsed.messages))
        conv_ids: dict[str, uuid.UUID] = {}
        for c in parsed.conversations:
            row = db.execute(
                insert(Conversation)
                .values(
                    id=uuid7(),
                    owner_id=owner_id,
                    external_id=c.external_id,
                    title=c.title,
                    folder=c.folder,
                    first_message_at=c.first_at,
                    last_message_at=c.last_at,
                    batch_id=batch.id,
                )
                .on_conflict_do_update(
                    constraint="uq_conversations_owner_external_id",
                    set_={"title": func.coalesce(Conversation.title, c.title), "updated_at": func.now()},
                )
                .returning(Conversation.id, Conversation.batch_id)
            ).one()
            conv_ids[c.external_id] = row[0]
        before = db.scalar(select(func.count()).select_from(Message).where(Message.owner_id == owner_id)) or 0
        values = [
            {
                "id": uuid7(),
                "owner_id": owner_id,
                "conversation_id": conv_ids[m.conversation_id],
                "source_ref": m.source_ref,
                "direction": planner.direction(m, parsed.owner_key, own),
                "sender_name": m.sender.name,
                "sender_profile_key": m.sender.key,
                "sent_at": m.sent_at,
                "subject": m.subject,
                "body": m.body,
                "folder": m.folder,
                "has_attachments": m.has_attachments,
                "batch_id": batch.id,
            }
            for m in parsed.messages
        ]
        for start in range(0, len(values), _CHUNK):
            db.execute(
                insert(Message)
                .values(values[start : start + _CHUNK])
                .on_conflict_do_nothing(constraint="uq_messages_owner_source_ref")
            )
        added = (
            db.scalar(select(func.count()).select_from(Message).where(Message.owner_id == owner_id)) or 0
        ) - before
        ids = list(conv_ids.values())
        db.execute(
            text(
                """
                UPDATE conversations c SET message_count = s.n, first_message_at = s.first, last_message_at = s.last
                FROM (SELECT conversation_id, count(*) n, min(sent_at) first, max(sent_at) last
                      FROM messages WHERE conversation_id = ANY(:ids) GROUP BY conversation_id) s
                WHERE c.id = s.conversation_id
                """
            ),
            {"ids": ids},
        )

        # Participants: link by exact profile URL; everyone else goes to review.
        existing = {
            (p.conversation_id, p.profile_key or "", reader.name_key(p.name) or "", p.placeholder)
            for p in db.scalars(
                select(ConversationParticipant).where(ConversationParticipant.conversation_id.in_(ids))
            )
        }
        keys = {pt.key for c in parsed.conversations for pt in c.participants if pt.key}
        by_key = _contacts_by_key(db, owner_id, keys)
        new_parts: list[ConversationParticipant] = []
        for c in parsed.conversations:
            cid = conv_ids[c.external_id]
            for pt in c.participants:
                ident = (cid, pt.key or "", reader.name_key(pt.name) or "", pt.placeholder)
                if ident in existing:
                    continue
                existing.add(ident)
                contact_id = by_key.get(pt.key) if pt.key else None
                part = ConversationParticipant(
                    id=uuid7(),
                    owner_id=owner_id,
                    conversation_id=cid,
                    profile_key=pt.key,
                    name=pt.name,
                    placeholder=pt.placeholder,
                    contact_id=contact_id,
                    match_method="profile_url" if contact_id else None,
                    matched_at=_now() if contact_id else None,
                )
                db.add(part)
                new_parts.append(part)
                if contact_id:
                    touched.add(contact_id)
        db.flush()
        # Everyone already linked in these conversations: a newer archive may bring new messages with them.
        touched.update(
            db.scalars(
                select(ConversationParticipant.contact_id).where(
                    ConversationParticipant.conversation_id.in_(ids),
                    ConversationParticipant.contact_id.is_not(None),
                )
            )
        )
        unlinked = [p for p in new_parts if p.contact_id is None]
        by_name = _contacts_by_name(db, owner_id, {n for p in unlinked if (n := reader.name_key(p.name))})
        for p in unlinked:
            _review(db, owner_id, imp.id, p, by_name)
        batch.contacts_existing = len({p.contact_id for p in new_parts if p.contact_id})
        batch.rows_unlinked = len(unlinked)
        batch.changes = {"messages_added": added, "conversations": len(conv_ids)}
        result["messages"] = {
            "messages_added": added,
            "conversations": len(conv_ids),
            "people_linked": batch.contacts_existing,
            "sent_to_review": len(unlinked),
        }

    # Invitations.
    if parsed.invitations:
        batch = _batch(db, owner_id, imp, "invitations", len(parsed.invitations))
        others = [planner.counterpart(i, parsed.owner_key) for i in parsed.invitations]
        by_key = _contacts_by_key(db, owner_id, {o.key for o in others if o.key})
        before = (
            db.scalar(select(func.count()).select_from(Invitation).where(Invitation.owner_id == owner_id))
            or 0
        )
        values = [
            {
                "id": uuid7(),
                "owner_id": owner_id,
                "source_ref": i.source_ref,
                "direction": i.direction,
                "counterpart_name": o.name,
                "counterpart_profile_key": o.key,
                "sent_at": i.sent_at,
                "message": i.message,
                "contact_id": by_key.get(o.key) if o.key else None,
                "batch_id": batch.id,
            }
            for i, o in zip(parsed.invitations, others, strict=True)
        ]
        for start in range(0, len(values), _CHUNK):
            db.execute(
                insert(Invitation)
                .values(values[start : start + _CHUNK])
                .on_conflict_do_nothing(constraint="uq_invitations_owner_source_ref")
            )
        added = (
            db.scalar(select(func.count()).select_from(Invitation).where(Invitation.owner_id == owner_id))
            or 0
        ) - before
        linked = sum(1 for v in values if v["contact_id"])
        batch.contacts_existing = linked
        batch.rows_unlinked = len(values) - linked
        batch.changes = {"invitations_added": added}
        result["invitations"] = {
            "invitations_added": added,
            "linked": linked,
            "not_connections": len(values) - linked,
        }

    # Connections: through the normal import, so rules, categories and provenance apply as for any export.
    if parsed.connections is not None:
        from app.modules.connections.filters import ConnectionFilters
        from app.modules.jobs import service as jobs
        from app.modules.jobs.repository import JobRepository
        from app.modules.uploads import service as uploads
        from app.modules.uploads.repository import UploadRepository

        already = db.scalar(
            select(Upload.id).where(Upload.owner_id == owner_id, Upload.sha256 == parsed.connections_sha)
        )
        if already is not None:
            result["connections"] = {"status": "already_imported"}
            imp.connections_upload_id = already
        elif import_connections:
            repo = UploadRepository(db, owner_id)
            accepted = uploads.accept(db, repo, files[reader.CONNECTIONS], "Connections.csv")
            started = jobs.start(
                db, repo, JobRepository(db, owner_id), accepted.upload.id, ConnectionFilters()
            )
            imp.connections_upload_id = accepted.upload.id
            result["connections"] = {"status": "processing", "job_id": str(started.job.id)}
        else:
            result["connections"] = {"status": "skipped"}

    if parsed.applications or parsed.saved_jobs or parsed.saved_items:
        result["career"] = career_import.apply(
            db, owner_id, parsed.applications, parsed.saved_jobs, parsed.saved_items
        )

    refresh_relationships(db, owner_id, list(touched))
    db.execute(delete(ArchiveFile).where(ArchiveFile.archive_import_id == imp.id))
    previous = (imp.result or {}).get("previous")
    if previous:
        result["previous"] = previous
    imp.status, imp.applied_at, imp.result = "applied", _now(), result
    audit.record(db, owner_id, "archive.applied", "archive_import", imp.id, result)
    log.info(
        "archive.applied",
        archive_import_id=str(imp.id),
        **{k: v for k, v in result.items() if k not in ("connections", "previous")},
    )
    return imp


# ---------------------------------------------------------------- after a newer connections import


def rematch(db: Session, owner_id: uuid.UUID) -> int:
    """Link waiting participants and invitations whose profile URL now belongs to a contact; close their reviews."""
    parts = list(
        db.scalars(
            select(ConversationParticipant).where(
                ConversationParticipant.owner_id == owner_id,
                ConversationParticipant.contact_id.is_(None),
                ConversationParticipant.profile_key.is_not(None),
            )
        )
    )
    inv_keys = set(
        db.scalars(
            select(Invitation.counterpart_profile_key).where(
                Invitation.owner_id == owner_id,
                Invitation.contact_id.is_(None),
                Invitation.counterpart_profile_key.is_not(None),
            )
        )
    )
    by_key = _contacts_by_key(
        db, owner_id, {p.profile_key for p in parts if p.profile_key} | {k for k in inv_keys if k}
    )
    if not by_key:
        return 0
    touched: set[uuid.UUID] = set()
    linked = 0
    for p in parts:
        cid = by_key.get(p.profile_key or "")
        if cid is None:
            continue
        p.contact_id, p.match_method, p.matched_at = cid, "profile_url", _now()
        touched.add(cid)
        linked += 1
        db.execute(
            update(MatchReview)
            .where(
                MatchReview.owner_id == owner_id, MatchReview.subject_id == p.id, MatchReview.status == "open"
            )
            .values(status="linked", resolved_contact_id=cid, resolved_by="auto", resolved_at=_now())
        )
    for key, cid in by_key.items():
        db.execute(
            update(Invitation)
            .where(
                Invitation.owner_id == owner_id,
                Invitation.contact_id.is_(None),
                Invitation.counterpart_profile_key == key,
            )
            .values(contact_id=cid)
        )
    db.flush()
    refresh_relationships(db, owner_id, list(touched))
    if linked:
        audit.record(
            db, owner_id, "archive.rematched", "contact", None, {"participants": linked}, actor="system"
        )
    return linked


# ---------------------------------------------------------------- relationship summary


_RELATIONSHIP_SQL = text(
    """
    UPDATE contacts c SET
        messages_sent = coalesce(s.sent, 0),
        messages_received = coalesce(s.received, 0),
        first_message_at = s.first_at,
        last_message_at = s.last_at,
        last_reply_at = s.last_reply
    FROM (
        SELECT ids.id AS contact_id,
               count(*) FILTER (WHERE m.direction = 'outbound') AS sent,
               count(*) FILTER (WHERE m.direction = 'inbound' AND (
                   (p.profile_key IS NOT NULL AND m.sender_profile_key = p.profile_key)
                   OR (p.profile_key IS NULL AND m.sender_profile_key IS NULL AND m.sender_name = p.name))) AS received,
               min(m.sent_at) AS first_at,
               max(m.sent_at) AS last_at,
               max(m.sent_at) FILTER (WHERE m.direction = 'inbound' AND (
                   (p.profile_key IS NOT NULL AND m.sender_profile_key = p.profile_key)
                   OR (p.profile_key IS NULL AND m.sender_profile_key IS NULL AND m.sender_name = p.name))) AS last_reply
        FROM unnest(CAST(:ids AS uuid[])) AS ids(id)
        LEFT JOIN conversation_participants p ON p.contact_id = ids.id
        LEFT JOIN messages m ON m.conversation_id = p.conversation_id
        GROUP BY ids.id
    ) s
    WHERE c.id = s.contact_id AND c.owner_id = :owner
    """
)


def refresh_relationships(db: Session, owner_id: uuid.UUID, contact_ids: list[uuid.UUID]) -> None:
    ids = list(dict.fromkeys(contact_ids))
    for start in range(0, len(ids), _CHUNK):
        db.execute(_RELATIONSHIP_SQL, {"ids": ids[start : start + _CHUNK], "owner": owner_id})
    for c in db.identity_map.values():
        if isinstance(c, Contact) and c.id in ids:
            db.expire(c)


# ---------------------------------------------------------------- review queue


def list_reviews(
    db: Session, owner_id: uuid.UUID, status: str, offset: int, limit: int
) -> tuple[list[tuple[MatchReview, Conversation]], int]:
    base = (
        select(MatchReview, Conversation)
        .join(ConversationParticipant, ConversationParticipant.id == MatchReview.subject_id)
        .join(Conversation, Conversation.id == ConversationParticipant.conversation_id)
        .where(MatchReview.owner_id == owner_id, MatchReview.status == status)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(
        base.order_by(
            func.jsonb_array_length(MatchReview.candidates).desc(),
            Conversation.message_count.desc(),
            MatchReview.id,
        )
        .offset(offset)
        .limit(limit)
    ).all()
    return [(r, c) for r, c in rows], total


def review_row(db: Session, owner_id: uuid.UUID, review_id: uuid.UUID) -> tuple[MatchReview, Conversation]:
    row = db.execute(
        select(MatchReview, Conversation)
        .join(ConversationParticipant, ConversationParticipant.id == MatchReview.subject_id)
        .join(Conversation, Conversation.id == ConversationParticipant.conversation_id)
        .where(MatchReview.id == review_id, MatchReview.owner_id == owner_id)
    ).first()
    if row is None:
        raise not_found()
    return row[0], row[1]


def _get_review(db: Session, owner_id: uuid.UUID, review_id: uuid.UUID) -> MatchReview:
    r = db.scalars(
        select(MatchReview).where(MatchReview.id == review_id, MatchReview.owner_id == owner_id)
    ).first()
    if r is None:
        raise not_found()
    return r


def _link(
    db: Session, owner_id: uuid.UUID, part: ConversationParticipant, contact_id: uuid.UUID
) -> set[uuid.UUID]:
    """Link this participant, and (when it has a profile URL) every other unlinked appearance of the same URL."""
    targets = [part]
    if part.profile_key:
        targets = list(
            db.scalars(
                select(ConversationParticipant).where(
                    ConversationParticipant.owner_id == owner_id,
                    ConversationParticipant.profile_key == part.profile_key,
                    ConversationParticipant.contact_id.is_(None),
                )
            )
        )
        if part not in targets:
            targets.append(part)
    for t in targets:
        t.contact_id, t.match_method, t.matched_at = contact_id, "manual", _now()
    ids = {t.id for t in targets}
    db.execute(
        update(MatchReview)
        .where(
            MatchReview.owner_id == owner_id, MatchReview.subject_id.in_(ids), MatchReview.status == "open"
        )
        .values(status="linked", resolved_contact_id=contact_id, resolved_by="user", resolved_at=_now())
    )
    if part.profile_key:
        db.execute(
            update(Invitation)
            .where(
                Invitation.owner_id == owner_id,
                Invitation.contact_id.is_(None),
                Invitation.counterpart_profile_key == part.profile_key,
            )
            .values(contact_id=contact_id)
        )
    return {contact_id}


def resolve_review(
    db: Session, owner_id: uuid.UUID, review_id: uuid.UUID, action: str, contact_id: uuid.UUID | None
) -> MatchReview:
    review = _get_review(db, owner_id, review_id)
    if review.status != "open":
        raise ConflictError("review.closed", "This item has already been resolved.")
    part = db.get(ConversationParticipant, review.subject_id)
    if part is None:
        raise not_found()
    if action == "dismiss":
        review.status, review.resolved_by, review.resolved_at = "dismissed", "user", _now()
        audit.record(db, owner_id, "review.dismissed", "match_review", review.id)
        return review
    if action == "link":
        if contact_id is None:
            raise UnprocessableError("review.contact_required", "Choose the contact this person is.")
        target = db.scalars(
            select(Contact.id).where(Contact.id == contact_id, Contact.owner_id == owner_id)
        ).first()
        if target is None:
            raise not_found()
        _link(db, owner_id, part, contact_id)
        audit.record(
            db, owner_id, "review.linked", "match_review", review.id, {"contact_id": str(contact_id)}
        )
    elif action == "create":
        if not part.profile_key:
            raise UnprocessableError(
                "review.no_profile_url",
                "This person has no profile URL in the archive, so a contact can't be created for them. "
                "Link them to an existing contact or dismiss.",
            )
        cid = sync.ensure_for_key(db, owner_id, part.profile_key, origin="archive")
        contact = db.get(Contact, cid)
        assert contact is not None
        if not contact.full_name and part.name:
            contact.full_name = part.name
        db.flush()
        resolve.refresh(db, owner_id, [cid])
        _link(db, owner_id, part, cid)
        db.execute(
            update(MatchReview)
            .where(MatchReview.id == review.id)
            .values(status="created", resolved_contact_id=cid, resolved_by="user", resolved_at=_now())
        )
        audit.record(
            db, owner_id, "review.created_contact", "match_review", review.id, {"contact_id": str(cid)}
        )
        contact_id = cid
    else:
        raise UnprocessableError("review.action", "Unknown action.")
    db.flush()
    assert contact_id is not None
    refresh_relationships(db, owner_id, [contact_id])
    db.refresh(review)
    return review


# ---------------------------------------------------------------- history on a contact


def contact_history(
    db: Session, owner_id: uuid.UUID, contact_id: uuid.UUID, max_messages: int = 500
) -> tuple[list[tuple[Conversation, list[Message]]], list[Invitation]]:
    convs = list(
        db.scalars(
            select(Conversation)
            .join(ConversationParticipant, ConversationParticipant.conversation_id == Conversation.id)
            .where(Conversation.owner_id == owner_id, ConversationParticipant.contact_id == contact_id)
            .distinct()
            .order_by(Conversation.last_message_at.desc().nulls_last())
        )
    )
    msgs: dict[uuid.UUID, list[Message]] = defaultdict(list)
    if convs:
        for m in db.scalars(
            select(Message)
            .where(Message.conversation_id.in_([c.id for c in convs]))
            .order_by(Message.sent_at.desc().nulls_last(), Message.id)
            .limit(max_messages)
        ):
            msgs[m.conversation_id].append(m)
    invitations = list(
        db.scalars(
            select(Invitation)
            .where(Invitation.owner_id == owner_id, Invitation.contact_id == contact_id)
            .order_by(Invitation.sent_at.desc().nulls_last())
        )
    )
    return [(c, list(reversed(msgs[c.id]))) for c in convs], invitations


def open_review_count(db: Session, owner_id: uuid.UUID) -> int:
    return int(
        db.scalar(select(func.count()).where(MatchReview.owner_id == owner_id, MatchReview.status == "open"))
        or 0
    )

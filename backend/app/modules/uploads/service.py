"""Accept an upload: validate it now, keep its bytes until processing finishes."""

import hashlib
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.modules.uploads import reader
from app.modules.uploads.models import Upload, UploadContent
from app.modules.uploads.repository import UploadRepository


@dataclass(frozen=True)
class Accepted:
    upload: Upload
    duplicate: bool


def accept(session: Session, repo: UploadRepository, data: bytes, filename: str | None) -> Accepted:
    inspection = reader.inspect(data, filename)  # raises FileProblem (422) with a plain message
    sha256 = hashlib.sha256(data).hexdigest()
    existing = repo.by_sha256(sha256)
    if existing is not None:  # the same bytes from the same user: one upload, one set of results
        return Accepted(existing, True)
    upload = Upload(
        original_filename=reader.safe_display_name(filename),
        size_bytes=len(data),
        sha256=sha256,
        encoding=inspection.encoding,
        delimiter=inspection.delimiter,
        header_row=inspection.header_row,
        columns=inspection.headers,
        column_map=inspection.column_map,
        unknown_columns=inspection.unknown_columns,
        warnings=inspection.warnings,
        data_rows=inspection.data_rows,
    )
    repo.add(upload)
    session.flush()
    session.add(UploadContent(upload_id=upload.id, content=data))
    return Accepted(upload, False)


def delete(session: Session, repo: UploadRepository, upload: Upload) -> None:
    """Deletes the upload; its stored content, job, results and issues go with it (ON DELETE CASCADE)."""
    session.delete(upload)

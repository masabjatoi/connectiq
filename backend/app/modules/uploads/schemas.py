import uuid
from datetime import datetime

from pydantic import BaseModel

from app.modules.jobs.models import ProcessingJob
from app.modules.uploads.models import Upload
from app.modules.uploads.schema import LABELS

DELIMITER_NAMES = {",": "comma", ";": "semicolon", "\t": "tab"}


class ColumnMatch(BaseModel):
    field: str
    label: str
    column: str


class UploadOut(BaseModel):
    id: uuid.UUID
    filename: str
    size_bytes: int
    data_rows: int
    encoding: str
    delimiter: str
    matched_columns: list[ColumnMatch]
    unknown_columns: list[str]
    warnings: list[str]
    created_at: datetime
    job_id: uuid.UUID | None
    job_status: str | None
    duplicate: bool = False

    @classmethod
    def build(cls, upload: Upload, *, job: ProcessingJob | None, duplicate: bool = False) -> "UploadOut":
        matched = [
            ColumnMatch(field=key, label=LABELS.get(key, key), column=upload.columns[index])
            for key, index in sorted(upload.column_map.items(), key=lambda kv: int(kv[1]))
        ]
        return cls(
            id=upload.id,
            filename=upload.original_filename,
            size_bytes=upload.size_bytes,
            data_rows=upload.data_rows,
            encoding=upload.encoding,
            delimiter=DELIMITER_NAMES.get(upload.delimiter, upload.delimiter),
            matched_columns=matched,
            unknown_columns=upload.unknown_columns,
            warnings=upload.warnings,
            created_at=upload.created_at,
            job_id=job.id if job else None,
            job_status=job.status if job else None,
            duplicate=duplicate,
        )

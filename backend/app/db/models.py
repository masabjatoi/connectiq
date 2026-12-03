"""Import every model so Alembic and the tests see the whole schema."""

from app.db.base import Base
from app.modules.auth.models import User, UserSession
from app.modules.connections.models import Connection, RowIssue
from app.modules.jobs.models import ProcessingJob
from app.modules.uploads.models import Upload, UploadContent

__all__ = [
    "Base",
    "Connection",
    "ProcessingJob",
    "RowIssue",
    "Upload",
    "UploadContent",
    "User",
    "UserSession",
]

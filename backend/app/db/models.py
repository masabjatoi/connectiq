"""Import every model so Alembic and the tests see the whole schema."""

from app.db.base import Base
from app.modules.auth.models import User, UserSession
from app.modules.connections.models import CategoryOverride, Connection, RowIssue
from app.modules.jobs.models import ProcessingJob
from app.modules.rules.models import ClassificationRule, CustomCategory
from app.modules.uploads.models import Upload, UploadContent

__all__ = [
    "Base",
    "CategoryOverride",
    "ClassificationRule",
    "Connection",
    "CustomCategory",
    "ProcessingJob",
    "RowIssue",
    "Upload",
    "UploadContent",
    "User",
    "UserSession",
]

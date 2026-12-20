"""Import every model so Alembic and the tests see the whole schema."""

from app.db.base import Base
from app.modules.archive.models import (
    ArchiveFile,
    ArchiveImport,
    Conversation,
    ConversationParticipant,
    Invitation,
    MatchReview,
    Message,
)
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User, UserSession
from app.modules.connections.models import CategoryOverride, Connection, RowIssue
from app.modules.contacts.models import Company, Contact, ContactFact, Evidence, ImportBatch
from app.modules.jobs.models import ProcessingJob
from app.modules.outreach.models import Outreach, OutreachMessage
from app.modules.people.models import ContactEvent, Person
from app.modules.priorities.models import ContactScore, DailyObjective, ScoreRun, ScoringModel
from app.modules.rules.models import ClassificationRule, CustomCategory
from app.modules.uploads.models import Upload, UploadContent

__all__ = [
    "ArchiveFile",
    "ArchiveImport",
    "AuditLog",
    "Base",
    "CategoryOverride",
    "ClassificationRule",
    "Company",
    "Connection",
    "Contact",
    "ContactEvent",
    "ContactFact",
    "ContactScore",
    "Conversation",
    "ConversationParticipant",
    "CustomCategory",
    "DailyObjective",
    "Evidence",
    "ImportBatch",
    "Invitation",
    "MatchReview",
    "Message",
    "Outreach",
    "OutreachMessage",
    "Person",
    "ProcessingJob",
    "RowIssue",
    "ScoreRun",
    "ScoringModel",
    "Upload",
    "UploadContent",
    "User",
    "UserSession",
]

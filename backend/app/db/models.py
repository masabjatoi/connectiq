"""Import every model so Alembic and the tests see the whole schema."""

from app.db.base import Base
from app.modules.activity.models import Activity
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
from app.modules.auth.models import AccountToken, User, UserSession
from app.modules.career.models import InterviewStage, Opportunity, ResumeVersion, SavedItem, SavedMedia
from app.modules.connections.models import CategoryOverride, Connection, RowIssue
from app.modules.contacts.models import Company, Contact, ContactFact, Evidence, ImportBatch
from app.modules.content.models import ContentPost, ContentRevision
from app.modules.enrichment.models import CompanyFact, EnrichmentRun
from app.modules.events.models import AppEvent
from app.modules.extension.models import ExtensionInstallation
from app.modules.founders.models import Finding, Founder, FounderSettings, Idea
from app.modules.jobs.models import ProcessingJob
from app.modules.linkedin.models import LinkedInAccount, LinkedInPublication, PublicationEvent
from app.modules.outreach.models import Outreach, OutreachMessage
from app.modules.people.models import ContactEvent, Person
from app.modules.priorities.models import (
    ContactScore,
    DailyObjective,
    RankingFeedback,
    ScoreRun,
    ScoringModel,
)
from app.modules.rules.models import ClassificationRule, CustomCategory
from app.modules.uploads.models import Upload, UploadContent
from app.modules.usage.models import UsageEvent

__all__ = [
    "AccountToken",
    "AppEvent",
    "ExtensionInstallation",
    "LinkedInAccount",
    "LinkedInPublication",
    "PublicationEvent",
    "CompanyFact",
    "EnrichmentRun",
    "Finding",
    "Founder",
    "FounderSettings",
    "Idea",
    "Activity",
    "ContentPost",
    "ContentRevision",
    "InterviewStage",
    "Opportunity",
    "RankingFeedback",
    "ResumeVersion",
    "SavedItem",
    "SavedMedia",
    "UsageEvent",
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

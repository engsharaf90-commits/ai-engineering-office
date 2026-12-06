"""Domain enumerations. Stored as plain strings in the database for forward compatibility."""
from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    CEO = "ceo"
    ADMIN = "admin"
    MANAGER = "manager"
    VIEWER = "viewer"


class Department(StrEnum):
    EXECUTIVE = "executive"
    PROJECT_MANAGEMENT = "project_management"
    TECHNICAL = "technical"
    MARKETING = "marketing"
    BUSINESS_DEVELOPMENT = "business_development"


class ModelTier(StrEnum):
    HIGH = "high"
    BALANCED = "balanced"
    LOW = "low"


class AgentStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"


class TaskStatus(StrEnum):
    NEW = "NEW"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    INTERNAL_REVIEW = "INTERNAL_REVIEW"
    REVISION = "REVISION"
    CEO_APPROVAL = "CEO_APPROVAL"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    OVERDUE = "OVERDUE"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


TERMINAL_TASK_STATUSES = {TaskStatus.COMPLETED, TaskStatus.REJECTED, TaskStatus.CANCELLED}


class Priority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class GateType(StrEnum):
    """Mandatory human approval gates (spec section 12)."""

    EXTERNAL_EMAIL = "external_email"
    SOCIAL_PUBLISH = "social_publish"
    TENDER_SUBMISSION = "tender_submission"
    FINANCIAL_COMMITMENT = "financial_commitment"
    CONTRACTUAL = "contractual"
    PAID_ADS = "paid_ads"
    CLIENT_DELIVERABLE = "client_deliverable"
    SAFETY_CRITICAL = "safety_critical"
    PERMANENT_DELETION = "permanent_deletion"
    EXTERNAL_SHARE = "external_share"
    DELIVERABLE_SIGNOFF = "deliverable_signoff"  # generic CEO sign-off of a task deliverable
    DESKTOP_MODIFICATION = "desktop_modification"  # change a drawing/model in AutoCAD/Revit on the CEO's PC


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Confidentiality(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


class IntegrationStatus(StrEnum):
    NOT_CONFIGURED = "not_configured"
    CONNECTED = "connected"
    DEMO = "demo"
    ERROR = "error"
    REVOKED = "revoked"
    DISABLED = "disabled"


class MessageType(StrEnum):
    REQUEST_ASSISTANCE = "request_assistance"
    HANDOFF = "handoff"
    INFO = "info"
    ESCALATION = "escalation"
    REVIEW_FEEDBACK = "review_feedback"
    REPLY = "reply"
    STATUS_REPORT = "status_report"

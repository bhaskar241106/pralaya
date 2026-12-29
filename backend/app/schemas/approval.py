"""Human-in-the-loop approval and audit event schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import utc_now
from app.schemas.enums import ApprovalActionType, ApprovalDecision


class ApprovalRequest(BaseModel):
    """Request to queue a consequential action for human review."""

    model_config = ConfigDict(extra="forbid")

    incident_id: UUID
    action_type: ApprovalActionType
    action_summary: str = Field(..., min_length=5, max_length=1500)


class ApprovalDecisionInput(BaseModel):
    """Authorised official's approval or rejection decision."""

    model_config = ConfigDict(extra="forbid")

    decision: ApprovalDecision
    decision_reason: str = Field(..., min_length=3, max_length=1500)


class Approval(BaseModel):
    """Human approval gate record for consequential official actions."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    approval_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    action_type: ApprovalActionType
    action_summary: str = Field(..., min_length=5, max_length=1500)
    requested_by: str = Field(..., min_length=2, max_length=120)
    reviewed_by: str | None = Field(default=None, max_length=120)
    decision: ApprovalDecision = ApprovalDecision.PENDING
    decision_reason: str | None = Field(default=None, max_length=1500)
    timestamp: datetime = Field(default_factory=utc_now)


class AuditEvent(BaseModel):
    """Immutable audit log event for security, governance, and traceability."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    event_id: UUID = Field(default_factory=uuid4)
    actor_id: str = Field(..., min_length=1, max_length=120)
    action: str = Field(..., min_length=2, max_length=120)
    resource_type: str = Field(..., min_length=2, max_length=120)
    resource_id: str = Field(..., min_length=1, max_length=120)
    timestamp: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)

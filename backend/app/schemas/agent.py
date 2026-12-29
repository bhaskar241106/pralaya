"""Agent orchestration task and finding schemas."""

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import utc_now
from app.schemas.enums import (
    AgentRole,
    ApprovalActionType,
    Department,
    FindingType,
    InformationTier,
    TaskPriority,
    TaskStatus,
)


class RecommendedAction(BaseModel):
    """Proposed consequential action requiring explicit human approval."""

    model_config = ConfigDict(extra="forbid")

    action_type: ApprovalActionType
    summary: str = Field(..., min_length=5, max_length=1000)
    target_department: Department
    requires_human_approval: bool = True


class AgentTask(BaseModel):
    """Typed task assigned by the Central Orchestrator to a specialist agent."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    task_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    assigned_agent: AgentRole
    department: Department
    task_description: str = Field(..., min_length=5, max_length=2000)
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    created_at: datetime = Field(default_factory=utc_now)


class AgentFinding(BaseModel):
    """Structured analysis produced by an agent. Never automatically verified evidence."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    finding_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    agent_id: AgentRole
    finding_type: FindingType
    finding_summary: str = Field(..., min_length=5, max_length=4000)
    evidence_references: list[UUID] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    uncertainty: str = Field(..., min_length=3, max_length=1000)
    information_tier: InformationTier = InformationTier.AGENT_ANALYSIS
    is_simulated: bool = True
    recommended_actions: list[RecommendedAction] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("information_tier")
    @classmethod
    def prevent_agent_claiming_verified_evidence(cls, value: InformationTier) -> InformationTier:
        """Enforce rule: an agent-generated finding can never become verified evidence."""
        if value == InformationTier.VERIFIED_EVIDENCE:
            raise ValueError(
                "Agent findings cannot have information_tier=VERIFIED_EVIDENCE; "
                "human/authoritative verification is required."
            )
        return value

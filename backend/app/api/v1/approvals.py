"""Human-in-the-loop approval, evidence verification, and audit log endpoints."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.database.session import get_db_session
from app.models.tables import EvidenceRecord
from app.schemas.api import UserProfile
from app.schemas.approval import Approval, ApprovalDecisionInput, AuditEvent
from app.schemas.enums import VerificationStatus
from app.schemas.evidence import Evidence
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission
from app.services.audit_service import AuditService
from app.services.incident_service import _to_evidence
from app.workflows.incident_workflow import IncidentWorkflowCoordinator

router = APIRouter(tags=["governance"])
workflow_coordinator = IncidentWorkflowCoordinator()
audit_service = AuditService()


class EvidenceVerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verification_status: VerificationStatus
    note: str = Field(..., min_length=3, max_length=1000)


@router.post("/evidence/{evidence_id}/verify", response_model=Evidence)
async def verify_evidence_item(
    evidence_id: UUID,
    payload: EvidenceVerifyInput,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.EVIDENCE_VERIFY)),
) -> Evidence:
    """Authorised officer verification for external/field evidence items."""
    row = await session.get(EvidenceRecord, str(evidence_id))
    if not row:
        raise ResourceNotFoundError(f"Evidence {evidence_id} not found")

    if row.is_simulated and payload.verification_status == VerificationStatus.VERIFIED:
        raise ConflictError(
            "Simulated placeholder evidence cannot be marked VERIFIED; "
            "mark CORROBORATING or attach field verification."
        )

    row.verification_status = payload.verification_status.value
    row.timestamp = datetime.now(UTC)
    await audit_service.log_event(
        session,
        actor_id=user.username,
        action=f"evidence.{payload.verification_status.value}",
        resource_type="evidence",
        resource_id=str(evidence_id),
        metadata={"note": payload.note, "incident_id": row.incident_id},
    )
    await session.commit()
    return _to_evidence(row)


@router.post("/approvals/{approval_id}/decision", response_model=Approval)
async def decide_approval(
    approval_id: UUID,
    payload: ApprovalDecisionInput,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.APPROVAL_DECIDE)),
) -> Approval:
    """Record an authorised official's approval, rejection, or deferral decision."""
    return await workflow_coordinator.decide_approval(
        session, approval_id, payload, reviewer_id=user.username
    )


@router.get("/audit", response_model=list[AuditEvent])
async def list_audit_events(
    session: AsyncSession = Depends(get_db_session),
    _user: UserProfile = Depends(require_permission(Permission.AUDIT_READ)),
) -> list[AuditEvent]:
    """Retrieve recent immutable audit trail records."""
    return await audit_service.list_events(session)

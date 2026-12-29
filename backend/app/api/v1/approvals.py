"""Human-in-the-loop approval and audit log endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.schemas.api import UserProfile
from app.schemas.approval import Approval, ApprovalDecisionInput, AuditEvent
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission
from app.services.audit_service import AuditService
from app.workflows.incident_workflow import IncidentWorkflowCoordinator

router = APIRouter(tags=["governance"])
workflow_coordinator = IncidentWorkflowCoordinator()
audit_service = AuditService()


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

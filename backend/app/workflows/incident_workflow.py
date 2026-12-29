"""End-to-end incident workflow coordinating storage, LangGraph swarm, audit, and human approval."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.orchestrator.graph import SwarmOrchestrator
from app.api.ws import ws_manager
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.models.tables import ApprovalRecord
from app.schemas.api import IncidentWorkflowResponse
from app.schemas.approval import Approval, ApprovalDecisionInput
from app.schemas.enums import AgentRole, ApprovalDecision, IncidentStatus
from app.schemas.incident import Incident, IncidentCreate
from app.services.audit_service import AuditService
from app.services.incident_service import IncidentService, _to_approval


class IncidentWorkflowCoordinator:
    """Coordinates persistence, agentic swarm orchestration, and human approval gates."""

    def __init__(
        self,
        incident_service: IncidentService | None = None,
        audit_service: AuditService | None = None,
        orchestrator: SwarmOrchestrator | None = None,
    ) -> None:
        self.incident_service = incident_service or IncidentService()
        self.audit_service = audit_service or AuditService()
        self.orchestrator = orchestrator or SwarmOrchestrator()

    async def submit_and_analyze(
        self,
        session: AsyncSession,
        payload: IncidentCreate,
        *,
        actor_id: str,
    ) -> IncidentWorkflowResponse:
        incident = await self.incident_service.create_incident(
            session, payload, created_by=actor_id
        )
        created_audit = await self.audit_service.log_event(
            session,
            actor_id=actor_id,
            action="incident.created",
            resource_type="incident",
            resource_id=str(incident.incident_id),
            metadata={"hazard_type": incident.hazard_type.value, "source": incident.source.value},
        )
        # Save the report before the slow analysis: it survives an analysis failure and
        # does not hold the database write lock while other reports arrive.
        await session.commit()
        return await self._execute_swarm_for_incident(
            session,
            incident,
            actor_id=actor_id,
            initial_audits=[created_audit],
        )

    async def analyze_existing_incident(
        self,
        session: AsyncSession,
        incident_id: UUID,
        *,
        actor_id: str,
    ) -> IncidentWorkflowResponse:
        incident = await self.incident_service.get_incident(session, incident_id)
        return await self._execute_swarm_for_incident(
            session,
            incident,
            actor_id=actor_id,
            initial_audits=[],
        )

    async def _execute_swarm_for_incident(
        self,
        session: AsyncSession,
        incident: Incident,
        *,
        actor_id: str,
        initial_audits: list,
    ) -> IncidentWorkflowResponse:
        swarm_state = await self.orchestrator.run(incident, requested_by=actor_id)
        tasks = swarm_state["tasks"]
        findings = swarm_state["findings"]
        evidence_items = swarm_state["evidence_items"]
        approvals = swarm_state["approvals"]
        summary = swarm_state["coordination_summary"]
        intelligence = swarm_state["intelligence"]

        await self.incident_service.persist_swarm_outputs(
            session,
            tasks=tasks,
            findings=findings,
            evidence_items=evidence_items,
            approvals=approvals,
        )
        await self.incident_service.save_intelligence(
            session, incident.incident_id, intelligence
        )
        updated_incident = await self.incident_service.update_incident_status(
            session, incident.incident_id, IncidentStatus.AWAITING_APPROVAL
        )

        specialist_findings = [
            f
            for f in findings
            if f.agent_id not in {AgentRole.SECURITY, AgentRole.COORDINATION}
        ]
        is_simulated = (
            all(f.is_simulated for f in specialist_findings)
            if specialist_findings
            else True
        )

        swarm_audit = await self.audit_service.log_event(
            session,
            actor_id="central_orchestrator_agent",
            action="swarm.workflow_completed",
            resource_type="incident",
            resource_id=str(incident.incident_id),
            metadata={
                "task_count": len(tasks),
                "finding_count": len(findings),
                "pending_approvals": len(approvals),
                "simulated": is_simulated,
            },
        )
        await session.commit()

        await ws_manager.broadcast(
            "incident_analyzed",
            {
                "incident_id": str(updated_incident.incident_id),
                "status": updated_incident.status.value,
                "finding_count": len(findings),
            },
        )

        return IncidentWorkflowResponse(
            incident=updated_incident,
            tasks=tasks,
            findings=findings,
            evidence=evidence_items,
            approvals=approvals,
            coordination_summary=summary,
            status=updated_incident.status,
            audit_events=[*initial_audits, swarm_audit],
            executed_at=datetime.now(UTC),
            is_simulated_workflow=is_simulated,
            intelligence=intelligence,
        )

    async def decide_approval(
        self,
        session: AsyncSession,
        approval_id: UUID,
        decision_input: ApprovalDecisionInput,
        *,
        reviewer_id: str,
    ) -> Approval:
        if decision_input.decision == ApprovalDecision.PENDING:
            raise ConflictError("Approval decision must be approved, rejected, or deferred.")

        row = await session.get(ApprovalRecord, str(approval_id))
        if not row:
            raise ResourceNotFoundError(f"Approval {approval_id} not found")
        if row.decision != ApprovalDecision.PENDING.value:
            raise ConflictError(
                f"Approval {approval_id} has already been reviewed ({row.decision})."
            )

        row.decision = decision_input.decision.value
        row.decision_reason = decision_input.decision_reason
        row.reviewed_by = reviewer_id
        row.timestamp = datetime.now(UTC)

        if decision_input.decision == ApprovalDecision.APPROVED:
            await self.incident_service.update_incident_status(
                session, UUID(row.incident_id), IncidentStatus.COORDINATED
            )

        await self.audit_service.log_event(
            session,
            actor_id=reviewer_id,
            action=f"approval.{decision_input.decision.value}",
            resource_type="approval",
            resource_id=str(approval_id),
            metadata={
                "incident_id": row.incident_id,
                "action_type": row.action_type,
                "reason": decision_input.decision_reason,
            },
        )
        await session.commit()

        approval = _to_approval(row)
        await ws_manager.broadcast(
            "approval_decided",
            {
                "approval_id": str(approval.approval_id),
                "incident_id": str(approval.incident_id),
                "decision": approval.decision.value,
                "reviewed_by": reviewer_id,
            },
        )
        return approval

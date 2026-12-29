"""Incident persistence and domain mapping service."""

from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.geospatial.spatial import point_to_wkt
from app.models.tables import (
    AgentFindingRecord,
    AgentTaskRecord,
    ApprovalRecord,
    AuditEventRecord,
    EvidenceRecord,
    IncidentRecord,
)
from app.schemas.agent import AgentFinding, AgentTask, RecommendedAction
from app.schemas.api import IncidentDetailResponse
from app.schemas.approval import Approval, AuditEvent
from app.schemas.common import GeoPoint
from app.schemas.enums import (
    AgentRole,
    ApprovalActionType,
    ApprovalDecision,
    Department,
    DeploymentScope,
    EvidenceSourceType,
    FindingType,
    HazardType,
    IncidentSource,
    IncidentStatus,
    InformationTier,
    LanguageCode,
    SeverityLevel,
    TaskPriority,
    TaskStatus,
    VerificationStatus,
)
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident, IncidentCreate
from app.schemas.intelligence import IncidentIntelligenceSummary
from app.security.sanitization import redact_sensitive_identifiers, sanitize_untrusted_text


def _to_incident(row: IncidentRecord) -> Incident:
    return Incident(
        incident_id=UUID(row.incident_id),
        hazard_type=HazardType(row.hazard_type),
        description=row.description,
        reported_location=row.reported_location,
        coordinates=GeoPoint(
            latitude=row.latitude,
            longitude=row.longitude,
            accuracy_meters=row.accuracy_meters,
            district=row.district,
            mandal=row.mandal,
        ),
        language=LanguageCode(row.language),
        source=IncidentSource(row.source),
        reported_at=row.reported_at,
        severity=SeverityLevel(row.severity),
        confidence=row.confidence,
        affected_people=row.affected_people,
        status=IncidentStatus(row.status),
        information_tier=InformationTier(row.information_tier),
        deployment_scope=DeploymentScope(row.deployment_scope),
        created_by=row.created_by,
    )


def _to_task(row: AgentTaskRecord) -> AgentTask:
    return AgentTask(
        task_id=UUID(row.task_id),
        incident_id=UUID(row.incident_id),
        assigned_agent=AgentRole(row.assigned_agent),
        department=Department(row.department),
        task_description=row.task_description,
        priority=TaskPriority(row.priority),
        status=TaskStatus(row.status),
        created_at=row.created_at,
    )


def _to_finding(row: AgentFindingRecord) -> AgentFinding:
    return AgentFinding(
        finding_id=UUID(row.finding_id),
        incident_id=UUID(row.incident_id),
        agent_id=AgentRole(row.agent_id),
        finding_type=FindingType(row.finding_type),
        finding_summary=row.finding_summary,
        evidence_references=[UUID(eid) for eid in (row.evidence_references or [])],
        confidence=row.confidence,
        uncertainty=row.uncertainty,
        information_tier=InformationTier(row.information_tier),
        is_simulated=row.is_simulated,
        recommended_actions=[
            RecommendedAction(**item) for item in (row.recommended_actions or [])
        ],
        created_at=row.created_at,
    )


def _to_evidence(row: EvidenceRecord) -> Evidence:
    location = (
        GeoPoint(
            latitude=row.latitude,
            longitude=row.longitude,
            district=row.district,
            mandal=row.mandal,
        )
        if row.latitude is not None and row.longitude is not None
        else None
    )
    return Evidence(
        evidence_id=UUID(row.evidence_id),
        incident_id=UUID(row.incident_id) if row.incident_id else None,
        source_type=EvidenceSourceType(row.source_type),
        source_reference=row.source_reference,
        observation=row.observation,
        timestamp=row.timestamp,
        location=location,
        reliability=row.reliability,
        verification_status=VerificationStatus(row.verification_status),
        information_tier=InformationTier(row.information_tier),
        is_simulated=row.is_simulated,
    )


def _to_approval(row: ApprovalRecord) -> Approval:
    return Approval(
        approval_id=UUID(row.approval_id),
        incident_id=UUID(row.incident_id),
        action_type=ApprovalActionType(row.action_type),
        action_summary=row.action_summary,
        requested_by=row.requested_by,
        reviewed_by=row.reviewed_by,
        decision=ApprovalDecision(row.decision),
        decision_reason=row.decision_reason,
        timestamp=row.timestamp,
    )


class IncidentService:
    """Repository and persistence service for incidents and swarm artifacts."""

    async def create_incident(
        self,
        session: AsyncSession,
        payload: IncidentCreate,
        *,
        created_by: str,
    ) -> Incident:
        cleaned_desc, _ = sanitize_untrusted_text(payload.description)
        minimized_desc = redact_sensitive_identifiers(cleaned_desc)
        cleaned_loc, _ = sanitize_untrusted_text(payload.reported_location, max_length=500)

        incident = Incident(
            hazard_type=payload.hazard_type,
            description=minimized_desc,
            reported_location=cleaned_loc,
            coordinates=payload.coordinates,
            language=payload.language,
            source=payload.source,
            severity=payload.severity,
            confidence=payload.confidence,
            affected_people=payload.affected_people,
            status=IncidentStatus.REPORTED,
            information_tier=InformationTier.CITIZEN_REPORTED,
            deployment_scope=payload.deployment_scope,
            created_by=created_by,
        )
        record = IncidentRecord(
            incident_id=str(incident.incident_id),
            hazard_type=incident.hazard_type.value,
            description=incident.description,
            reported_location=incident.reported_location,
            latitude=incident.coordinates.latitude,
            longitude=incident.coordinates.longitude,
            accuracy_meters=incident.coordinates.accuracy_meters,
            district=incident.coordinates.district,
            mandal=incident.coordinates.mandal,
            geom_wkt=point_to_wkt(incident.coordinates),
            language=incident.language.value,
            source=incident.source.value,
            reported_at=incident.reported_at,
            severity=incident.severity.value,
            confidence=incident.confidence,
            affected_people=incident.affected_people,
            status=incident.status.value,
            information_tier=incident.information_tier.value,
            deployment_scope=incident.deployment_scope.value,
            created_by=incident.created_by,
        )
        session.add(record)
        await session.flush()
        return incident

    async def get_incident(self, session: AsyncSession, incident_id: UUID) -> Incident:
        row = await session.get(IncidentRecord, str(incident_id))
        if not row:
            raise ResourceNotFoundError(f"Incident {incident_id} not found")
        return _to_incident(row)

    async def list_incidents(self, session: AsyncSession, limit: int = 50) -> list[Incident]:
        stmt = select(IncidentRecord).order_by(desc(IncidentRecord.reported_at)).limit(limit)
        rows = (await session.execute(stmt)).scalars().all()
        return [_to_incident(row) for row in rows]

    async def update_incident_status(
        self, session: AsyncSession, incident_id: UUID, status: IncidentStatus
    ) -> Incident:
        row = await session.get(IncidentRecord, str(incident_id))
        if not row:
            raise ResourceNotFoundError(f"Incident {incident_id} not found")
        row.status = status.value
        await session.flush()
        return _to_incident(row)

    async def persist_swarm_outputs(
        self,
        session: AsyncSession,
        *,
        tasks: list[AgentTask],
        findings: list[AgentFinding],
        evidence_items: list[Evidence],
        approvals: list[Approval],
    ) -> None:
        for task in tasks:
            session.add(
                AgentTaskRecord(
                    task_id=str(task.task_id),
                    incident_id=str(task.incident_id),
                    assigned_agent=task.assigned_agent.value,
                    department=task.department.value,
                    task_description=task.task_description,
                    priority=task.priority.value,
                    status=task.status.value,
                    created_at=task.created_at,
                )
            )
        for ev in evidence_items:
            session.add(
                EvidenceRecord(
                    evidence_id=str(ev.evidence_id),
                    incident_id=str(ev.incident_id) if ev.incident_id else None,
                    source_type=ev.source_type.value,
                    source_reference=ev.source_reference,
                    observation=ev.observation,
                    timestamp=ev.timestamp,
                    latitude=ev.location.latitude if ev.location else None,
                    longitude=ev.location.longitude if ev.location else None,
                    district=ev.location.district if ev.location else None,
                    mandal=ev.location.mandal if ev.location else None,
                    reliability=ev.reliability,
                    verification_status=ev.verification_status.value,
                    information_tier=ev.information_tier.value,
                    is_simulated=ev.is_simulated,
                )
            )
        for finding in findings:
            session.add(
                AgentFindingRecord(
                    finding_id=str(finding.finding_id),
                    incident_id=str(finding.incident_id),
                    agent_id=finding.agent_id.value,
                    finding_type=finding.finding_type.value,
                    finding_summary=finding.finding_summary,
                    evidence_references=[str(ref) for ref in finding.evidence_references],
                    confidence=finding.confidence,
                    uncertainty=finding.uncertainty,
                    information_tier=finding.information_tier.value,
                    is_simulated=finding.is_simulated,
                    recommended_actions=[
                        rec.model_dump(mode="json") for rec in finding.recommended_actions
                    ],
                    created_at=finding.created_at,
                )
            )
        for approval in approvals:
            session.add(
                ApprovalRecord(
                    approval_id=str(approval.approval_id),
                    incident_id=str(approval.incident_id),
                    action_type=approval.action_type.value,
                    action_summary=approval.action_summary,
                    requested_by=approval.requested_by,
                    reviewed_by=approval.reviewed_by,
                    decision=approval.decision.value,
                    decision_reason=approval.decision_reason,
                    timestamp=approval.timestamp,
                )
            )
        await session.flush()

    async def save_intelligence(
        self,
        session: AsyncSession,
        incident_id: UUID,
        intelligence: IncidentIntelligenceSummary | None,
    ) -> None:
        if intelligence is None:
            return
        row = await session.get(IncidentRecord, str(incident_id))
        if row:
            row.intelligence_json = intelligence.model_dump(mode="json")
            await session.flush()

    async def get_incident_detail(
        self, session: AsyncSession, incident_id: UUID
    ) -> IncidentDetailResponse:
        row = await session.get(IncidentRecord, str(incident_id))
        if not row:
            raise ResourceNotFoundError(f"Incident {incident_id} not found")
        incident = _to_incident(row)
        intelligence = (
            IncidentIntelligenceSummary(**row.intelligence_json)
            if row.intelligence_json
            else None
        )
        inc_str = str(incident_id)

        tasks = (
            (
                await session.execute(
                    select(AgentTaskRecord).where(AgentTaskRecord.incident_id == inc_str)
                )
            )
            .scalars()
            .all()
        )
        findings = (
            (
                await session.execute(
                    select(AgentFindingRecord).where(AgentFindingRecord.incident_id == inc_str)
                )
            )
            .scalars()
            .all()
        )
        evidence_rows = (
            (
                await session.execute(
                    select(EvidenceRecord).where(EvidenceRecord.incident_id == inc_str)
                )
            )
            .scalars()
            .all()
        )
        approvals = (
            (
                await session.execute(
                    select(ApprovalRecord).where(ApprovalRecord.incident_id == inc_str)
                )
            )
            .scalars()
            .all()
        )
        audit_rows = (
            (
                await session.execute(
                    select(AuditEventRecord)
                    .where(AuditEventRecord.resource_id == inc_str)
                    .order_by(desc(AuditEventRecord.timestamp))
                )
            )
            .scalars()
            .all()
        )

        return IncidentDetailResponse(
            incident=incident,
            tasks=[_to_task(t) for t in tasks],
            findings=[_to_finding(f) for f in findings],
            evidence=[_to_evidence(e) for e in evidence_rows],
            approvals=[_to_approval(a) for a in approvals],
            audit_events=[
                AuditEvent(
                    event_id=UUID(ev.event_id),
                    actor_id=ev.actor_id,
                    action=ev.action,
                    resource_type=ev.resource_type,
                    resource_id=ev.resource_id,
                    timestamp=ev.timestamp,
                    metadata=ev.metadata_json or {},
                )
                for ev in audit_rows
            ],
            intelligence=intelligence,
        )

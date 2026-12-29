"""Transport and Roads specialist agent."""

from app.agents.base import AgentRunResult, SpecialistAgent
from app.schemas.agent import AgentFinding, AgentTask, RecommendedAction
from app.schemas.enums import (
    AgentRole,
    ApprovalActionType,
    Department,
    EvidenceSourceType,
    FindingType,
    InformationTier,
    VerificationStatus,
)
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident


class TransportAndRoadsAgent(SpecialistAgent):
    agent_role = AgentRole.TRANSPORT
    department = Department.TRANSPORT_AND_ROADS
    finding_type = FindingType.TRANSPORT_DISRUPTION

    async def execute(self, incident: Incident, task: AgentTask) -> AgentRunResult:
        cleaned_desc, _ = self.tools.sanitize_report_text(incident.description)
        nearby = self.tools.lookup_nearby_infrastructure(incident.coordinates, radius_km=12.0)
        road_assets = [
            item for item in nearby if item["department"] == Department.TRANSPORT_AND_ROADS.value
        ]

        road_name = (
            road_assets[0]["name"]
            if road_assets
            else "No arterial road node within 12 km"
        )
        simulated_evidence = Evidence(
            incident_id=incident.incident_id,
            source_type=EvidenceSourceType.SIMULATED_MOCK,
            source_reference="SIMULATED-R&B-CORRIDOR-01",
            observation=f"[SIMULATED] Road corridor proximity: {road_name}.",
            location=incident.coordinates,
            reliability=0.5,
            verification_status=VerificationStatus.UNVERIFIED,
            information_tier=InformationTier.EXTERNAL_INFORMATION,
            is_simulated=True,
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=cleaned_desc,
            spatial_context=road_assets or nearby[:2],
        )

        finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=self.agent_role,
            finding_type=self.finding_type,
            finding_summary=(
                f"[SIMULATED] Transport & road accessibility check: {inference.summary}"
            ),
            evidence_references=[simulated_evidence.evidence_id],
            confidence=inference.confidence,
            uncertainty=inference.uncertainty,
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=inference.is_simulated,
            recommended_actions=[
                RecommendedAction(
                    action_type=ApprovalActionType.ROAD_CLOSURE_NOTICE,
                    summary=(
                        "Evaluate temporary traffic diversion advisory "
                        "for inundated road segments."
                    ),
                    target_department=Department.TRANSPORT_AND_ROADS,
                    requires_human_approval=True,
                )
            ],
        )
        return AgentRunResult(finding=finding, evidence_items=[simulated_evidence])

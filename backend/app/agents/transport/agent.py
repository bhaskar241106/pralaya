"""Transport and Roads specialist agent."""

from app.agents.base import AgentRunResult, SpecialistAgent
from app.schemas.agent import AgentTask
from app.schemas.enums import (
    AgentRole,
    ApprovalActionType,
    Department,
    EvidenceSourceType,
    FindingType,
)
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

        evidence = self._build_evidence(
            incident,
            live_source_type=EvidenceSourceType.ROAD_INSPECTION,
            live_source_ref="OSM-OSRM-ROADS",
            offline_source_ref="OFFLINE-RB-CORRIDOR-01",
            own_assets=road_assets,
            nearby=nearby,
            context_label="Road & bridge corridor",
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=self._brief(incident, cleaned_desc),
            spatial_context=road_assets or nearby[:2],
        )

        finding = self._build_finding(
            incident,
            inference,
            title="Transport & Road Accessibility",
            own_assets=road_assets,
            nearby=nearby,
            evidence=evidence,
            action_type=ApprovalActionType.ROAD_CLOSURE_NOTICE,
        )
        return AgentRunResult(finding=finding, evidence_items=[evidence])

"""Municipal Administration specialist agent."""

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


class MunicipalAdministrationAgent(SpecialistAgent):
    agent_role = AgentRole.MUNICIPAL
    department = Department.MUNICIPAL_ADMINISTRATION
    finding_type = FindingType.URBAN_DRAINAGE_IMPACT

    async def execute(self, incident: Incident, task: AgentTask) -> AgentRunResult:
        cleaned_desc, _ = self.tools.sanitize_report_text(incident.description)
        nearby = self.tools.lookup_nearby_infrastructure(incident.coordinates, radius_km=12.0)
        municipal_assets = [
            item
            for item in nearby
            if item["department"] == Department.MUNICIPAL_ADMINISTRATION.value
        ]

        evidence = self._build_evidence(
            incident,
            live_source_type=EvidenceSourceType.FIELD_VERIFICATION,
            live_source_ref="OSM-OVERPASS-MUNICIPAL",
            offline_source_ref="OFFLINE-MAUD-DRAIN-01",
            own_assets=municipal_assets,
            nearby=nearby,
            context_label="Municipal drainage & shelters",
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=self._brief(incident, cleaned_desc),
            spatial_context=municipal_assets or nearby[:2],
        )

        finding = self._build_finding(
            incident,
            inference,
            title="Municipal Drainage & Settlements",
            own_assets=municipal_assets,
            nearby=nearby,
            evidence=evidence,
            action_type=ApprovalActionType.SHELTER_ACTIVATION,
        )
        return AgentRunResult(finding=finding, evidence_items=[evidence])

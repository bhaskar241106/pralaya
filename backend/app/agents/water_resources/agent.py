"""Water Resources specialist agent."""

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


class WaterResourcesAgent(SpecialistAgent):
    agent_role = AgentRole.WATER_RESOURCES
    department = Department.WATER_RESOURCES
    finding_type = FindingType.HYDROLOGICAL_ASSESSMENT

    async def execute(self, incident: Incident, task: AgentTask) -> AgentRunResult:
        cleaned_desc, injection_flags = self.tools.sanitize_report_text(incident.description)
        nearby = self.tools.lookup_nearby_infrastructure(incident.coordinates, radius_km=12.0)
        water_assets = [
            item for item in nearby if item["department"] == Department.WATER_RESOURCES.value
        ]

        evidence = self._build_evidence(
            incident,
            live_source_type=EvidenceSourceType.GAUGE_TELEMETRY,
            live_source_ref="OPEN-METEO-GLOFAS",
            offline_source_ref="OFFLINE-WR-GAUGE-01",
            own_assets=water_assets,
            nearby=nearby,
            context_label="Hydrology & canal proximity",
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=self._brief(incident, cleaned_desc),
            spatial_context=water_assets or nearby[:2],
        )

        uncertainty_note = (
            f" Security note: sanitized untrusted report flags={injection_flags}."
            if injection_flags
            else ""
        )

        finding = self._build_finding(
            incident,
            inference,
            title="Water Resources",
            own_assets=water_assets,
            nearby=nearby,
            evidence=evidence,
            action_type=ApprovalActionType.VERIFY_EVIDENCE,
            note=uncertainty_note,
        )
        return AgentRunResult(finding=finding, evidence_items=[evidence])

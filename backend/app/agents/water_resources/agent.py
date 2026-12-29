"""Water Resources specialist agent."""

from app.agents.base import AgentRunResult, SpecialistAgent
from app.schemas.agent import AgentTask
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

        simulated_evidence = Evidence(
            incident_id=incident.incident_id,
            source_type=EvidenceSourceType.SIMULATED_MOCK,
            source_reference="SIMULATED-WR-GAUGE-01",
            observation=(
                f"[SIMULATED] Nearest canal/reservoir reference: "
                f"{water_assets[0]['name'] if water_assets else 'No mapped gauge in 12 km'}. "
                "Live irrigation telemetry is not connected in Milestone 1."
            ),
            location=incident.coordinates,
            reliability=0.45,
            verification_status=VerificationStatus.UNVERIFIED,
            information_tier=InformationTier.EXTERNAL_INFORMATION,
            is_simulated=True,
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
            evidence=simulated_evidence,
            action_type=ApprovalActionType.VERIFY_EVIDENCE,
            note=uncertainty_note,
        )
        return AgentRunResult(finding=finding, evidence_items=[simulated_evidence])

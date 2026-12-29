"""Municipal Administration specialist agent."""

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

        drain_name = (
            municipal_assets[0]["name"]
            if municipal_assets
            else "No local municipal drain asset seeded"
        )
        simulated_evidence = Evidence(
            incident_id=incident.incident_id,
            source_type=EvidenceSourceType.SIMULATED_MOCK,
            source_reference="SIMULATED-MAUD-DRAIN-01",
            observation=(
                f"[SIMULATED] Storm drain check around {incident.reported_location}: "
                f"{drain_name}."
            ),
            location=incident.coordinates,
            reliability=0.45,
            verification_status=VerificationStatus.UNVERIFIED,
            information_tier=InformationTier.EXTERNAL_INFORMATION,
            is_simulated=True,
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=cleaned_desc,
            spatial_context=municipal_assets or nearby[:2],
        )

        finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=self.agent_role,
            finding_type=self.finding_type,
            finding_summary=(
                f"[SIMULATED] Municipal drainage and settlement check: {inference.summary}"
            ),
            evidence_references=[simulated_evidence.evidence_id],
            confidence=inference.confidence,
            uncertainty=inference.uncertainty,
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=inference.is_simulated,
            recommended_actions=[
                RecommendedAction(
                    action_type=ApprovalActionType.SHELTER_ACTIVATION,
                    summary=(
                        "Place nearby municipal ward relief shelter on standby "
                        "pending field confirmation."
                    ),
                    target_department=Department.MUNICIPAL_ADMINISTRATION,
                    requires_human_approval=True,
                )
            ],
        )
        return AgentRunResult(finding=finding, evidence_items=[simulated_evidence])

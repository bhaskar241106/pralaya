"""Home and Public Safety specialist agent."""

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


class HomeAndPublicSafetyAgent(SpecialistAgent):
    agent_role = AgentRole.PUBLIC_SAFETY
    department = Department.HOME_AND_PUBLIC_SAFETY
    finding_type = FindingType.PUBLIC_SAFETY_TRIAGE

    async def execute(self, incident: Incident, task: AgentTask) -> AgentRunResult:
        cleaned_desc, _ = self.tools.sanitize_report_text(incident.description)
        nearby = self.tools.lookup_nearby_infrastructure(incident.coordinates, radius_km=12.0)
        safety_assets = [
            item
            for item in nearby
            if item["department"] == Department.HOME_AND_PUBLIC_SAFETY.value
        ]

        safety_name = (
            safety_assets[0]["name"]
            if safety_assets
            else "No emergency node within 12 km"
        )
        simulated_evidence = Evidence(
            incident_id=incident.incident_id,
            source_type=EvidenceSourceType.SIMULATED_MOCK,
            source_reference="SIMULATED-SAFETY-HOSP-01",
            observation=f"[SIMULATED] Nearest emergency/hospital node: {safety_name}.",
            location=incident.coordinates,
            reliability=0.5,
            verification_status=VerificationStatus.UNVERIFIED,
            information_tier=InformationTier.EXTERNAL_INFORMATION,
            is_simulated=True,
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=cleaned_desc,
            spatial_context=safety_assets or nearby[:2],
        )

        finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=self.agent_role,
            finding_type=self.finding_type,
            finding_summary=(
                f"[SIMULATED] Public safety & emergency access triage: {inference.summary}"
            ),
            evidence_references=[simulated_evidence.evidence_id],
            confidence=inference.confidence,
            uncertainty=inference.uncertainty,
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=inference.is_simulated,
            recommended_actions=[
                RecommendedAction(
                    action_type=ApprovalActionType.DISPATCH_RESPONSE_TEAM,
                    summary=(
                        "Stage SDRF/fire/medical rapid assessment team "
                        "subject to official approval."
                    ),
                    target_department=Department.HOME_AND_PUBLIC_SAFETY,
                    requires_human_approval=True,
                )
            ],
        )
        return AgentRunResult(finding=finding, evidence_items=[simulated_evidence])

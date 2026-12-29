"""Parameterized specialist agents covering Cyclone, Coastal, Health, and Energy."""

from dataclasses import dataclass

from app.agents.base import AgentRunResult, AgentToolBoundary, SpecialistAgent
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
from app.services.ai_provider import AIProvider


@dataclass(frozen=True)
class SpecialistProfile:
    agent_role: AgentRole
    department: Department
    finding_type: FindingType
    source_ref: str
    domain_label: str
    action_type: ApprovalActionType
    action_summary: str


class DepartmentSpecialistAgent(SpecialistAgent):
    """Reusable specialist agent parameterized by departmental profile (zero code duplication)."""

    def __init__(
        self,
        profile: SpecialistProfile,
        ai_provider: AIProvider,
        tools: AgentToolBoundary,
    ) -> None:
        super().__init__(ai_provider, tools)
        self.profile = profile
        self.agent_role = profile.agent_role
        self.department = profile.department
        self.finding_type = profile.finding_type

    async def execute(self, incident: Incident, task: AgentTask) -> AgentRunResult:
        cleaned_desc, _ = self.tools.sanitize_report_text(incident.description)
        nearby = self.tools.lookup_nearby_infrastructure(incident.coordinates, radius_km=12.0)
        dept_assets = [item for item in nearby if item["department"] == self.department.value]
        asset_note = (
            dept_assets[0]["name"]
            if dept_assets
            else f"No {self.profile.domain_label} asset in 12 km"
        )

        is_sim = bool(dept_assets[0].get("is_simulated", True)) if dept_assets else True
        simulated_evidence = Evidence(
            incident_id=incident.incident_id,
            source_type=(
                EvidenceSourceType.SIMULATED_MOCK
                if is_sim
                else EvidenceSourceType.FIELD_VERIFICATION
            ),
            source_reference=self.profile.source_ref,
            observation=(
                f"[{'OFFLINE REF' if is_sim else 'LIVE OSM'}] {self.profile.domain_label} "
                f"context near {incident.reported_location}: {asset_note}."
            ),
            location=incident.coordinates,
            reliability=0.5 if is_sim else 0.78,
            verification_status=VerificationStatus.UNVERIFIED,
            information_tier=InformationTier.EXTERNAL_INFORMATION,
            is_simulated=is_sim,
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=cleaned_desc,
            spatial_context=dept_assets or nearby[:2],
        )

        finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=self.agent_role,
            finding_type=self.finding_type,
            finding_summary=(
                f"{self.profile.domain_label}: {inference.summary}"
            ),
            evidence_references=[simulated_evidence.evidence_id],
            confidence=inference.confidence,
            uncertainty=inference.uncertainty,
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=inference.is_simulated,
            recommended_actions=[
                RecommendedAction(
                    action_type=self.profile.action_type,
                    summary=self.profile.action_summary,
                    target_department=self.department,
                    requires_human_approval=True,
                )
            ],
        )
        return AgentRunResult(finding=finding, evidence_items=[simulated_evidence])


EXTENDED_SPECIALIST_PROFILES: tuple[SpecialistProfile, ...] = (
    SpecialistProfile(
        agent_role=AgentRole.CYCLONE,
        department=Department.CYCLONE_INTELLIGENCE,
        finding_type=FindingType.CYCLONE_CONTEXT,
        source_ref="SIMULATED-IMD-CYCLONE-01",
        domain_label="Cyclone & Rainfall (IMD-aligned stub)",
        action_type=ApprovalActionType.ISSUE_ADVISORY,
        action_summary="Cross-check latest official IMD cyclone/rainfall bulletin before alert.",
    ),
    SpecialistProfile(
        agent_role=AgentRole.COASTAL,
        department=Department.COASTAL_INTELLIGENCE,
        finding_type=FindingType.COASTAL_SURGE_CONTEXT,
        source_ref="SIMULATED-INCOIS-SURGE-01",
        domain_label="Coastal Surge & Tide (INCOIS-aligned stub)",
        action_type=ApprovalActionType.ISSUE_ADVISORY,
        action_summary="Verify coastal tide/storm-surge height against official INCOIS bulletin.",
    ),
    SpecialistProfile(
        agent_role=AgentRole.HEALTH,
        department=Department.HEALTH_INTELLIGENCE,
        finding_type=FindingType.HEALTH_ACCESS_RISK,
        source_ref="SIMULATED-HEALTH-GGH-01",
        domain_label="Health & Hospital Continuity",
        action_type=ApprovalActionType.DISPATCH_RESPONSE_TEAM,
        action_summary="Confirm ambulance access and hospital standby generator status.",
    ),
    SpecialistProfile(
        agent_role=AgentRole.ENERGY,
        department=Department.ENERGY_INTELLIGENCE,
        finding_type=FindingType.ENERGY_INFRASTRUCTURE_RISK,
        source_ref="SIMULATED-ENERGY-GRID-01",
        domain_label="Power & Substation Continuity",
        action_type=ApprovalActionType.INTER_DEPARTMENT_COORDINATION,
        action_summary=(
            "Verify 132kV substation perimeter protection and critical hospital feeders."
        ),
    ),
)

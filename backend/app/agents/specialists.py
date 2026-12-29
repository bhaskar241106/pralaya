"""Parameterized specialist agents covering Cyclone, Coastal, Health, and Energy."""

from dataclasses import dataclass

from app.agents.base import AgentRunResult, AgentToolBoundary, SpecialistAgent
from app.schemas.agent import AgentTask
from app.schemas.enums import (
    AgentRole,
    ApprovalActionType,
    Department,
    EvidenceSourceType,
    FindingType,
)
from app.schemas.incident import Incident
from app.services.ai_provider import AIProvider


@dataclass(frozen=True)
class SpecialistProfile:
    agent_role: AgentRole
    department: Department
    finding_type: FindingType
    source_ref: str
    offline_ref: str
    live_source_type: EvidenceSourceType
    domain_label: str
    action_type: ApprovalActionType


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
        evidence = self._build_evidence(
            incident,
            live_source_type=self.profile.live_source_type,
            live_source_ref=self.profile.source_ref,
            offline_source_ref=self.profile.offline_ref,
            own_assets=dept_assets,
            nearby=nearby,
            context_label=self.profile.domain_label,
        )

        inference = await self.ai_provider.analyze_incident_context(
            department=self.department.value,
            incident_summary=self._brief(incident, cleaned_desc),
            spatial_context=dept_assets or nearby[:2],
        )

        finding = self._build_finding(
            incident,
            inference,
            title=self.profile.domain_label,
            own_assets=dept_assets,
            nearby=nearby,
            evidence=evidence,
            action_type=self.profile.action_type,
        )
        return AgentRunResult(finding=finding, evidence_items=[evidence])


EXTENDED_SPECIALIST_PROFILES: tuple[SpecialistProfile, ...] = (
    SpecialistProfile(
        agent_role=AgentRole.CYCLONE,
        department=Department.CYCLONE_INTELLIGENCE,
        finding_type=FindingType.CYCLONE_CONTEXT,
        source_ref="OPEN-METEO-CYCLONE",
        offline_ref="OFFLINE-CYCLONE-01",
        live_source_type=EvidenceSourceType.RAINFALL_OBSERVATION,
        domain_label="Cyclone & Wind Telemetry",
        action_type=ApprovalActionType.ISSUE_ADVISORY,
    ),
    SpecialistProfile(
        agent_role=AgentRole.COASTAL,
        department=Department.COASTAL_INTELLIGENCE,
        finding_type=FindingType.COASTAL_SURGE_CONTEXT,
        source_ref="OPEN-METEO-COASTAL",
        offline_ref="OFFLINE-COASTAL-01",
        live_source_type=EvidenceSourceType.RAINFALL_OBSERVATION,
        domain_label="Coastal Pressure & Wind",
        action_type=ApprovalActionType.ISSUE_ADVISORY,
    ),
    SpecialistProfile(
        agent_role=AgentRole.HEALTH,
        department=Department.HEALTH_INTELLIGENCE,
        finding_type=FindingType.HEALTH_ACCESS_RISK,
        source_ref="OSM-OVERPASS-HEALTH",
        offline_ref="OFFLINE-HEALTH-GGH-01",
        live_source_type=EvidenceSourceType.FIELD_VERIFICATION,
        domain_label="Health & Hospital Continuity",
        action_type=ApprovalActionType.DISPATCH_RESPONSE_TEAM,
    ),
    SpecialistProfile(
        agent_role=AgentRole.ENERGY,
        department=Department.ENERGY_INTELLIGENCE,
        finding_type=FindingType.ENERGY_INFRASTRUCTURE_RISK,
        source_ref="OSM-OVERPASS-ENERGY",
        offline_ref="OFFLINE-ENERGY-GRID-01",
        live_source_type=EvidenceSourceType.FIELD_VERIFICATION,
        domain_label="Power & Substation Continuity",
        action_type=ApprovalActionType.INTER_DEPARTMENT_COORDINATION,
    ),
)

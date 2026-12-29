"""LangGraph-powered Central Orchestrator for all 12 PRALAYA-X capabilities."""

import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentToolBoundary, SpecialistAgent
from app.agents.coordination.agent import RevenueCoordinationAgent
from app.agents.municipal.agent import MunicipalAdministrationAgent
from app.agents.public_safety.agent import HomeAndPublicSafetyAgent
from app.agents.specialists import EXTENDED_SPECIALIST_PROFILES, DepartmentSpecialistAgent
from app.agents.transport.agent import TransportAndRoadsAgent
from app.agents.water_resources.agent import WaterResourcesAgent
from app.geospatial.dependency_graph import traverse_dependency_cascades
from app.geospatial.routing import compute_alternative_routes
from app.geospatial.spatial import compute_spatial_intersection
from app.schemas.agent import AgentFinding, AgentTask
from app.schemas.approval import Approval
from app.schemas.enums import (
    AgentRole,
    Department,
    FindingType,
    HazardType,
    InformationTier,
    SeverityLevel,
    TaskPriority,
    TaskStatus,
)
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident
from app.schemas.intelligence import (
    CascadePath,
    ExposedAsset,
    IncidentIntelligenceSummary,
    IntegrityCheckResult,
    RouteOption,
    ScenarioOption,
)
from app.security.integrity import DataIntegrityGate
from app.services.ai_provider import AIProvider, get_ai_provider
from app.services.planner import build_and_validate_scenarios, build_spoken_briefing
from app.services.weather_provider import fetch_weather_context


class SwarmGraphState(TypedDict):
    """Typed LangGraph execution state passed between orchestration nodes."""

    incident: Incident
    requested_by: str
    started_at_mono: float
    integrity: IntegrityCheckResult | None
    selected_departments: list[Department]
    tasks: list[AgentTask]
    findings: list[AgentFinding]
    evidence_items: list[Evidence]
    exposed_assets: list[ExposedAsset]
    hazard_buffer_km: float
    hazard_footprint_geojson: dict
    cascades: list[CascadePath]
    routes: list[RouteOption]
    disrupted_segments: list[list[list[float]]]
    scenarios: list[ScenarioOption]
    approvals: list[Approval]
    coordination_summary: str
    intelligence: IncidentIntelligenceSummary | None


_ROLE_BY_DEPARTMENT: dict[Department, AgentRole] = {
    Department.CYCLONE_INTELLIGENCE: AgentRole.CYCLONE,
    Department.COASTAL_INTELLIGENCE: AgentRole.COASTAL,
    Department.WATER_RESOURCES: AgentRole.WATER_RESOURCES,
    Department.MUNICIPAL_ADMINISTRATION: AgentRole.MUNICIPAL,
    Department.TRANSPORT_AND_ROADS: AgentRole.TRANSPORT,
    Department.HOME_AND_PUBLIC_SAFETY: AgentRole.PUBLIC_SAFETY,
    Department.HEALTH_INTELLIGENCE: AgentRole.HEALTH,
    Department.ENERGY_INTELLIGENCE: AgentRole.ENERGY,
}


def select_departments_for_incident(incident: Incident) -> list[Department]:
    """Central Orchestrator routing logic activating only needed specialist capabilities."""
    text = incident.description.lower()
    departments: list[Department] = []

    if incident.hazard_type in {HazardType.CYCLONE, HazardType.MULTI_HAZARD} or any(
        k in text for k in ("cyclone", "wind", "storm", "తుఫాను")
    ):
        departments.append(Department.CYCLONE_INTELLIGENCE)

    if incident.hazard_type in {
        HazardType.COASTAL_SURGE,
        HazardType.CYCLONE,
        HazardType.MULTI_HAZARD,
    } or any(k in text for k in ("coastal", "surge", "tide", "సముద్ర")) :
        departments.append(Department.COASTAL_INTELLIGENCE)

    if incident.hazard_type in {
        HazardType.FLOOD,
        HazardType.DAM_CANAL_OVERFLOW,
        HazardType.MULTI_HAZARD,
        HazardType.CYCLONE,
    } or any(k in text for k in ("canal", "river", "water", "కాలువ", "నీరు", "వరద")):
        departments.append(Department.WATER_RESOURCES)

    if incident.hazard_type in {
        HazardType.URBAN_WATERLOGGING,
        HazardType.FLOOD,
        HazardType.MULTI_HAZARD,
    } or any(k in text for k in ("drain", "settlement", "ward", "నీటితో", "ప్రాంతంలో")):
        departments.append(Department.MUNICIPAL_ADMINISTRATION)

    if incident.hazard_type in {
        HazardType.ROAD_DISRUPTION,
        HazardType.MULTI_HAZARD,
        HazardType.FLOOD,
        HazardType.LANDSLIDE,
    } or any(k in text for k in ("road", "bridge", "రోడ్డు", "వంతెన")):
        departments.append(Department.TRANSPORT_AND_ROADS)

    if (
        incident.hazard_type in {HazardType.PUBLIC_SAFETY, HazardType.MULTI_HAZARD}
        or incident.severity in {SeverityLevel.HIGH, SeverityLevel.CRITICAL}
        or incident.affected_people > 0
        or any(k in text for k in ("hospital", "ambulance", "trapped", "rescue"))
    ):
        departments.append(Department.HOME_AND_PUBLIC_SAFETY)
        departments.append(Department.HEALTH_INTELLIGENCE)

    if incident.hazard_type in {
        HazardType.POWER_OUTAGE,
        HazardType.CYCLONE,
        HazardType.MULTI_HAZARD,
    } or any(k in text for k in ("power", "substation", "electricity", "విద్యుత్")):
        departments.append(Department.ENERGY_INTELLIGENCE)

    if not departments:
        departments.append(Department.HOME_AND_PUBLIC_SAFETY)

    return list(dict.fromkeys(departments))


class SwarmOrchestrator:
    """Central LangGraph orchestrator implementing the 12-capability / 7-operation flow."""

    def __init__(
        self,
        ai_provider: AIProvider | None = None,
        integrity_gate: DataIntegrityGate | None = None,
    ) -> None:
        self.ai_provider = ai_provider or get_ai_provider()
        self.integrity_gate = integrity_gate or DataIntegrityGate()
        self.tools = AgentToolBoundary()
        self.specialists: dict[Department, SpecialistAgent] = {
            Department.WATER_RESOURCES: WaterResourcesAgent(self.ai_provider, self.tools),
            Department.MUNICIPAL_ADMINISTRATION: MunicipalAdministrationAgent(
                self.ai_provider, self.tools
            ),
            Department.TRANSPORT_AND_ROADS: TransportAndRoadsAgent(self.ai_provider, self.tools),
            Department.HOME_AND_PUBLIC_SAFETY: HomeAndPublicSafetyAgent(
                self.ai_provider, self.tools
            ),
        }
        for profile in EXTENDED_SPECIALIST_PROFILES:
            self.specialists[profile.department] = DepartmentSpecialistAgent(
                profile, self.ai_provider, self.tools
            )

        self.coordinator = RevenueCoordinationAgent()
        self._graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(SwarmGraphState)
        builder.add_node("security_integrity", self._node_security_integrity)
        builder.add_node("triage_and_route", self._node_triage_and_route)
        builder.add_node("run_specialists", self._node_run_specialists)
        builder.add_node("spatial_and_cascades", self._node_spatial_and_cascades)
        builder.add_node("planning_and_validation", self._node_planning_and_validation)
        builder.add_node("coordinate_and_propose", self._node_coordinate_and_propose)

        builder.add_edge(START, "security_integrity")
        builder.add_edge("security_integrity", "triage_and_route")
        builder.add_edge("triage_and_route", "run_specialists")
        builder.add_edge("run_specialists", "spatial_and_cascades")
        builder.add_edge("spatial_and_cascades", "planning_and_validation")
        builder.add_edge("planning_and_validation", "coordinate_and_propose")
        builder.add_edge("coordinate_and_propose", END)
        return builder.compile()

    async def _node_security_integrity(self, state: SwarmGraphState) -> dict:
        """Capability 12 / Op 06: SHA-256, freshness, and replay protection."""
        incident = state["incident"]
        integrity = self.integrity_gate.evaluate(
            payload=incident.model_dump(mode="json"),
            text_to_check=incident.description,
            reported_at=incident.reported_at,
        )
        sec_finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=AgentRole.SECURITY,
            finding_type=FindingType.SECURITY_INTEGRITY,
            finding_summary=(
                f"Data Integrity Gate: {integrity.status.value.upper()} "
                f"(SHA-256 {integrity.sha256_digest[:12]}..., replay={integrity.replay_detected})."
            ),
            evidence_references=[],
            confidence=0.98,
            uncertainty=(
                "Hash proves payload integrity and replay state, not ground-truth accuracy."
            ),
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=False,
        )
        return {"integrity": integrity, "findings": [sec_finding]}

    async def _node_triage_and_route(self, state: SwarmGraphState) -> dict:
        """Capability 01: Central Orchestrator routes to relevant specialist capabilities."""
        incident = state["incident"]
        departments = select_departments_for_incident(incident)
        priority = (
            TaskPriority.URGENT
            if incident.severity in {SeverityLevel.HIGH, SeverityLevel.CRITICAL}
            else TaskPriority.NORMAL
        )

        tasks = [
            AgentTask(
                incident_id=incident.incident_id,
                assigned_agent=_ROLE_BY_DEPARTMENT[dept],
                department=dept,
                task_description=(
                    f"Assess {incident.hazard_type.value} report at {incident.reported_location} "
                    f"within {dept.value} mandate."
                ),
                priority=priority,
                status=TaskStatus.PENDING,
            )
            for dept in departments
        ]
        return {"selected_departments": departments, "tasks": tasks}

    async def _node_run_specialists(self, state: SwarmGraphState) -> dict:
        """Capabilities 02-09: Execute activated departmental specialist agents."""
        incident = state["incident"]
        updated_tasks: list[AgentTask] = []
        findings: list[AgentFinding] = list(state.get("findings", []))
        evidence_items: list[Evidence] = []

        for task in state["tasks"]:
            agent = self.specialists.get(task.department)
            if agent is None:
                updated_tasks.append(task.model_copy(update={"status": TaskStatus.ESCALATED}))
                continue

            running_task = task.model_copy(update={"status": TaskStatus.RUNNING})
            result = await agent.execute(incident, running_task)
            updated_tasks.append(running_task.model_copy(update={"status": TaskStatus.COMPLETED}))
            findings.append(result.finding)
            evidence_items.extend(result.evidence_items)

        return {
            "tasks": updated_tasks,
            "findings": findings,
            "evidence_items": evidence_items,
        }

    async def _node_spatial_and_cascades(self, state: SwarmGraphState) -> dict:
        """Capability 10 / Op 01 & Op 02: Spatial intersection + BFS + weather context."""
        incident = state["incident"]
        weather = await fetch_weather_context(incident.coordinates)
        buffer_km, footprint_geojson, exposed = compute_spatial_intersection(
            incident.coordinates,
            severity=incident.severity,
        )
        cascades = traverse_dependency_cascades(exposed)

        exposed_names = [a.name for a in exposed if a.within_hazard_buffer]
        impact_finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=AgentRole.IMPACT_ANALYSIS,
            finding_type=FindingType.CASCADING_IMPACT,
            finding_summary=(
                f"[{'SIMULATED' if weather.is_simulated else 'LIVE WEATHER'}] Spatial buffer "
                f"({buffer_km} km) intersected {len(exposed_names)} assets; BFS traversed "
                f"{len(cascades)} cascade chains. Weather ({weather.source}): "
                f"{weather.rainfall_mm_hr} mm/hr rain, {weather.wind_speed_kmh} km/h wind."
            ),
            evidence_references=[],
            confidence=0.72,
            uncertainty="Illustrative dependency topology; requires calibrated hydrological data.",
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=True,
        )
        return {
            "hazard_buffer_km": buffer_km,
            "hazard_footprint_geojson": footprint_geojson,
            "exposed_assets": exposed,
            "cascades": cascades,
            "findings": [*state["findings"], impact_finding],
        }

    async def _node_planning_and_validation(self, state: SwarmGraphState) -> dict:
        """Capability 11 / Op 03, 04, 05: Dijkstra routing + constraint checks + scenario rank."""
        incident = state["incident"]
        routes, disrupted_segments = compute_alternative_routes(state["exposed_assets"])
        scenarios = build_and_validate_scenarios(
            incident=incident,
            exposed_assets=state["exposed_assets"],
            cascades=state["cascades"],
            routes=routes,
        )
        feasible_count = sum(1 for s in scenarios if s.feasible)
        plan_finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=AgentRole.PLANNING,
            finding_type=FindingType.PLANNING_VALIDATION,
            finding_summary=(
                f"Evaluated {len(routes)} Dijkstra routes ({len(disrupted_segments)} disrupted "
                f"segments avoided) and validated {feasible_count}/{len(scenarios)} feasible "
                "preparedness options."
            ),
            evidence_references=[],
            confidence=0.84,
            uncertainty="Travel times use baseline simulated road weights.",
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=True,
        )
        return {
            "routes": routes,
            "disrupted_segments": disrupted_segments,
            "scenarios": scenarios,
            "findings": [*state["findings"], plan_finding],
        }

    async def _node_coordinate_and_propose(self, state: SwarmGraphState) -> dict:
        """Revenue & Coordination + Op 07: Consolidate & prepare Human Approval Gate."""
        incident = state["incident"]
        consolidated_finding, summary, approvals = self.coordinator.consolidate(
            incident,
            state["findings"],
            requested_by=state["requested_by"],
        )
        all_findings = [*state["findings"], consolidated_finding]

        elapsed_ms = round((time.monotonic() - state["started_at_mono"]) * 1000.0, 2)
        spoken_text = build_spoken_briefing(
            incident=incident,
            exposed_assets=state["exposed_assets"],
            cascades=state["cascades"],
            options=state["scenarios"],
        )

        intelligence = IncidentIntelligenceSummary(
            integrity=state["integrity"],
            hazard_buffer_km=state["hazard_buffer_km"],
            hazard_footprint_geojson=state["hazard_footprint_geojson"],
            exposed_assets=state["exposed_assets"],
            cascade_paths=state["cascades"],
            alternative_routes=state["routes"],
            disrupted_segments=state["disrupted_segments"],
            scenario_options=state["scenarios"],
            spoken_briefing_text=spoken_text,
            evaluation_metrics={
                "end_to_end_latency_ms": elapsed_ms,
                "capabilities_activated": len(state["tasks"]) + 4,
                "exposed_assets_in_buffer": sum(
                    1 for a in state["exposed_assets"] if a.within_hazard_buffer
                ),
                "cascade_paths_found": len(state["cascades"]),
                "feasible_options": sum(1 for s in state["scenarios"] if s.feasible),
                "audit_completeness": "full",
            },
        )
        return {
            "findings": all_findings,
            "coordination_summary": summary,
            "approvals": approvals,
            "intelligence": intelligence,
        }

    async def run(self, incident: Incident, *, requested_by: str) -> SwarmGraphState:
        """Execute the full LangGraph orchestration workflow for a validated incident."""
        initial_state: SwarmGraphState = {
            "incident": incident,
            "requested_by": requested_by,
            "started_at_mono": time.monotonic(),
            "integrity": None,
            "selected_departments": [],
            "tasks": [],
            "findings": [],
            "evidence_items": [],
            "exposed_assets": [],
            "hazard_buffer_km": 0.0,
            "hazard_footprint_geojson": {},
            "cascades": [],
            "routes": [],
            "disrupted_segments": [],
            "scenarios": [],
            "approvals": [],
            "coordination_summary": "",
            "intelligence": None,
        }
        return await self._graph.ainvoke(initial_state)

"""LangGraph-powered Central Orchestrator with live telemetry streaming & real data."""

import asyncio
import time
from functools import partial
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentToolBoundary, SpecialistAgent
from app.agents.coordination.agent import RevenueCoordinationAgent
from app.agents.municipal.agent import MunicipalAdministrationAgent
from app.agents.public_safety.agent import HomeAndPublicSafetyAgent
from app.agents.specialists import EXTENDED_SPECIALIST_PROFILES, DepartmentSpecialistAgent
from app.agents.transport.agent import TransportAndRoadsAgent
from app.agents.water_resources.agent import WaterResourcesAgent
from app.api.ws import ws_manager
from app.core.logging import get_logger
from app.geospatial.dependency_graph import traverse_dependency_cascades
from app.geospatial.routing import compute_alternative_routes
from app.geospatial.spatial import compute_spatial_intersection, hazard_radius_for_severity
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
    AgentTraceStep,
    CascadePath,
    ExposedAsset,
    IncidentIntelligenceSummary,
    IntegrityCheckResult,
    RouteOption,
    ScenarioOption,
)
from app.security.integrity import DataIntegrityGate
from app.services.ai_provider import AIProvider, get_ai_provider
from app.services.assessment import evidence_score
from app.services.claim_check import leave_out_unreported
from app.services.live_activity import set_live_agent
from app.services.live_feeds import (
    fetch_live_osm_infrastructure,
    fetch_live_osrm_route,
    fetch_point_weather_live,
)
from app.services.planner import build_and_validate_scenarios, build_spoken_briefing


class SwarmGraphState(TypedDict):
    """Typed LangGraph execution state passed between orchestration nodes."""

    incident: Incident
    requested_by: str
    started_at_mono: float
    integrity: IntegrityCheckResult | None
    weather_context: dict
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
    agent_trace: list[AgentTraceStep]
    intelligence: IncidentIntelligenceSummary | None


logger = get_logger(__name__)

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
    } or any(k in text for k in ("coastal", "surge", "tide", "సముద్ర")):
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
    """Central LangGraph orchestrator streaming live telemetry & real geospatial/weather tools."""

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

    async def _emit_trace(
        self,
        trace_list: list[AgentTraceStep],
        *,
        agent_id: str,
        stage: str,
        tool_name: str,
        status: str,
        started_mono: float,
        summary: str,
        data_source: str,
    ) -> list[AgentTraceStep]:
        step = AgentTraceStep(
            step_index=len(trace_list) + 1,
            agent_id=agent_id,
            stage=stage,
            tool_name=tool_name,
            status=status,
            latency_ms=round((time.monotonic() - started_mono) * 1000.0, 1),
            summary=summary,
            data_source=data_source,
        )
        updated = [*trace_list, step]
        await ws_manager.broadcast("agent_trace", step.model_dump(mode="json"))
        return updated

    async def _announce(
        self,
        incident: Incident,
        agent: AgentRole,
        state: str,
        message: str,
        *,
        started_mono: float | None = None,
        **extra: Any,
    ) -> None:
        """Tell consoles what an agent is doing right now (running, done, failed, waiting)."""
        await ws_manager.broadcast(
            "agent_status",
            {
                "incident_id": str(incident.incident_id),
                "agent_id": agent.value,
                "state": state,
                "message": message[:240],
                "latency_ms": (
                    round((time.monotonic() - started_mono) * 1000.0, 1) if started_mono else None
                ),
                **extra,
            },
        )

    def _build_graph(self):
        builder = StateGraph(SwarmGraphState)
        builder.add_node("security_integrity", self._node_security_integrity)
        builder.add_node("live_context_and_spatial", self._node_live_context_and_spatial)
        builder.add_node("triage_and_route", self._node_triage_and_route)
        builder.add_node("run_specialists", self._node_run_specialists)
        builder.add_node("planning_and_validation", self._node_planning_and_validation)
        builder.add_node("coordinate_and_propose", self._node_coordinate_and_propose)

        builder.add_edge(START, "security_integrity")
        builder.add_edge("security_integrity", "live_context_and_spatial")
        builder.add_edge("live_context_and_spatial", "triage_and_route")
        builder.add_edge("triage_and_route", "run_specialists")
        builder.add_edge("run_specialists", "planning_and_validation")
        builder.add_edge("planning_and_validation", "coordinate_and_propose")
        builder.add_edge("coordinate_and_propose", END)
        return builder.compile()

    async def _node_security_integrity(self, state: SwarmGraphState) -> dict:
        t0 = time.monotonic()
        incident = state["incident"]
        await self._announce(
            incident, AgentRole.SECURITY, "running", "Checking the report for tampering and repeats"
        )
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
            confidence=1.0,  # A checksum and replay test either pass or fail
            uncertainty=(
                "Hash verifies payload integrity and replay state, not ground-truth accuracy."
            ),
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=False,
        )
        trace = await self._emit_trace(
            state["agent_trace"],
            agent_id=AgentRole.SECURITY.value,
            stage="Security Gate",
            tool_name="sha256_replay_guard",
            status="completed",
            started_mono=t0,
            summary=f"Digest {integrity.sha256_digest[:10]}... -> {integrity.status.value}",
            data_source="cryptographic-local",
        )
        await self._announce(
            incident,
            AgentRole.SECURITY,
            "done",
            f"Report check: {integrity.status.value}",
            started_mono=t0,
        )
        return {"integrity": integrity, "findings": [sec_finding], "agent_trace": trace}

    async def _node_live_context_and_spatial(self, state: SwarmGraphState) -> dict:
        """Fetch live Open-Meteo weather + live OSM Overpass assets + BFS cascades."""
        incident = state["incident"]
        trace = list(state["agent_trace"])

        t_w = time.monotonic()
        await self._announce(
            incident, AgentRole.ORCHESTRATOR, "running", "Reading live weather and river levels"
        )
        weather = await fetch_point_weather_live(
            incident.coordinates.latitude,
            incident.coordinates.longitude,
        )
        discharge = weather.get("river_discharge_m3s", 0.0)
        trace = await self._emit_trace(
            trace,
            agent_id=AgentRole.ORCHESTRATOR.value,
            stage="Weather & River Telemetry",
            tool_name="fetch_open_meteo_live",
            status="completed",
            started_mono=t_w,
            summary=(
                f"{weather['temperature_c']}C, {weather['precipitation_mm']} mm rain, "
                f"{weather['wind_speed_kmh']} km/h wind, river {discharge} m3/s"
            ),
            data_source=str(weather["source"]),
        )

        await self._announce(
            incident,
            AgentRole.ORCHESTRATOR,
            "running",
            "Weather received. Waiting for the impact map",
        )

        t_s = time.monotonic()
        await self._announce(
            incident, AgentRole.IMPACT_ANALYSIS, "running", "Finding hospitals, roads and bridges"
        )
        buffer_km = hazard_radius_for_severity(incident.severity)
        _, footprint_geojson, fallback_exposed = compute_spatial_intersection(
            incident.coordinates,
            severity=incident.severity,
        )
        live_osm_assets = await fetch_live_osm_infrastructure(
            incident.coordinates,
            radius_meters=int(buffer_km * 1000),
        )
        exposed = live_osm_assets if live_osm_assets else fallback_exposed

        trace = await self._emit_trace(
            trace,
            agent_id=AgentRole.IMPACT_ANALYSIS.value,
            stage="Spatial Query",
            tool_name="osm_overpass_spatial_intersect",
            status="completed",
            started_mono=t_s,
            summary=(
                f"Located {len(exposed)} assets within {buffer_km} km buffer "
                f"({'Live OSM' if live_osm_assets else 'Offline Ref'})."
            ),
            data_source="osm-overpass-live" if live_osm_assets else "offline-ap-ref",
        )

        t_c = time.monotonic()
        await self._announce(
            incident, AgentRole.IMPACT_ANALYSIS, "running", "Tracing knock-on failures"
        )
        cascades = traverse_dependency_cascades(exposed)
        trace = await self._emit_trace(
            trace,
            agent_id=AgentRole.IMPACT_ANALYSIS.value,
            stage="Cascade Graph",
            tool_name="bfs_dependency_traversal",
            status="completed",
            started_mono=t_c,
            summary=f"Traversed {len(cascades)} potential multi-hop infrastructure cascade paths.",
            data_source="typed-dependency-graph",
        )

        await self._announce(
            incident,
            AgentRole.IMPACT_ANALYSIS,
            "done",
            f"{len(exposed)} places mapped, {len(cascades)} knock-on risks",
            started_mono=t_s,
        )

        score, basis = evidence_score(
            incident=incident,
            map_quality=1.0 if live_osm_assets else 0.2 if exposed else 0.0,
            weather=weather,
        )
        exposed_names = [a.name for a in exposed if a.within_hazard_buffer]
        impact_finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=AgentRole.IMPACT_ANALYSIS,
            finding_type=FindingType.CASCADING_IMPACT,
            finding_summary=(
                f"[{'LIVE' if weather['is_live'] else 'OFFLINE'}] Spatial buffer ({buffer_km} km) "
                f"found {len(exposed_names)} infrastructure assets; BFS traced {len(cascades)} "
                f"cascade paths. Weather ({weather['source']}): {weather['precipitation_mm']} mm "
                f"rain, {weather['wind_speed_kmh']} km/h wind (gusts {weather['wind_gusts_kmh']})."
            ),
            evidence_references=[],
            confidence=score,
            uncertainty=f"{basis} Knock-on links are possible risks, not observed failures.",
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=not bool(live_osm_assets),
        )

        return {
            "weather_context": weather,
            "hazard_buffer_km": buffer_km,
            "hazard_footprint_geojson": footprint_geojson,
            "exposed_assets": exposed,
            "cascades": cascades,
            "findings": [*state["findings"], impact_finding],
            "agent_trace": trace,
        }

    async def _node_triage_and_route(self, state: SwarmGraphState) -> dict:
        t0 = time.monotonic()
        incident = state["incident"]
        await self._announce(
            incident, AgentRole.ORCHESTRATOR, "running", "Choosing which specialists are needed"
        )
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
        trace = await self._emit_trace(
            state["agent_trace"],
            agent_id=AgentRole.ORCHESTRATOR.value,
            stage="Orchestrator Triage",
            tool_name="langgraph_capability_router",
            status="completed",
            started_mono=t0,
            summary=f"Dispatched {len(tasks)} specialist tasks: {[d.value for d in departments]}",
            data_source="langgraph-orchestrator",
        )
        await self._announce(
            incident,
            AgentRole.ORCHESTRATOR,
            "done",
            f"Sent {len(tasks)} specialists to work",
            started_mono=t0,
            selected=[t.assigned_agent.value for t in tasks],
        )
        return {"selected_departments": departments, "tasks": tasks, "agent_trace": trace}

    async def _node_run_specialists(self, state: SwarmGraphState) -> dict:
        incident = state["incident"]
        nearby = [a.model_dump() for a in state["exposed_assets"]]
        self.tools.set_live_spatial_context(nearby)
        self.tools.set_weather_context(state["weather_context"])
        updated_tasks: list[AgentTask] = []
        findings: list[AgentFinding] = list(state.get("findings", []))
        evidence_items: list[Evidence] = []
        trace = list(state["agent_trace"])

        for task in state["tasks"]:
            t0 = time.monotonic()
            agent = self.specialists.get(task.department)
            if agent is None:
                updated_tasks.append(task.model_copy(update={"status": TaskStatus.ESCALATED}))
                continue

            running_task = task.model_copy(update={"status": TaskStatus.RUNNING})
            await self._announce(
                incident,
                task.assigned_agent,
                "running",
                f"Assessing {incident.hazard_type.value.replace('_', ' ')} risk",
            )
            set_live_agent(
                str(incident.incident_id),
                task.assigned_agent.value,
                partial(leave_out_unreported, incident=incident, assets=nearby),
            )
            try:
                result = await agent.execute(incident, running_task)
            except Exception as exc:
                # One specialist failing must not cost officials the rest of the assessment.
                logger.error(
                    "specialist_failed", agent_id=task.assigned_agent.value, error=str(exc)
                )
                updated_tasks.append(running_task.model_copy(update={"status": TaskStatus.FAILED}))
                failure = "Could not finish. This area was not assessed"
                trace = await self._emit_trace(
                    trace,
                    agent_id=task.assigned_agent.value,
                    stage="Specialist Execution",
                    tool_name=f"analyze_{task.department.value}",
                    status="failed",
                    started_mono=t0,
                    summary=failure,
                    data_source=self.ai_provider.provider_name,
                )
                await self._announce(
                    incident, task.assigned_agent, "failed", failure, started_mono=t0
                )
                continue
            updated_tasks.append(running_task.model_copy(update={"status": TaskStatus.COMPLETED}))
            findings.append(result.finding)
            evidence_items.extend(result.evidence_items)

            trace = await self._emit_trace(
                trace,
                agent_id=task.assigned_agent.value,
                stage="Specialist Execution",
                tool_name=f"analyze_{task.department.value}",
                status="completed",
                started_mono=t0,
                summary=result.finding.finding_summary[:140],
                data_source=self.ai_provider.provider_name,
            )
            await self._announce(
                incident,
                task.assigned_agent,
                "done",
                result.finding.finding_summary,
                started_mono=t0,
                confidence=result.finding.confidence,
                action=next((a.summary for a in result.finding.recommended_actions), None),
            )

        return {
            "tasks": updated_tasks,
            "findings": findings,
            "evidence_items": evidence_items,
            "agent_trace": trace,
        }

    async def _node_planning_and_validation(self, state: SwarmGraphState) -> dict:
        t0 = time.monotonic()
        incident = state["incident"]
        trace = list(state["agent_trace"])

        await self._announce(
            incident, AgentRole.PLANNING, "running", "Finding safe routes and testing the options"
        )
        routes, disrupted_segments = compute_alternative_routes(state["exposed_assets"])

        # Live road routes to the nearest facility of each kind, so each option has a real time
        candidates: list[ExposedAsset] = []
        for ptype in ("hospital", "relief_shelter", "emergency_station", "power_substation"):
            same_type = [a for a in state["exposed_assets"] if a.asset_type == ptype]
            if same_type:
                candidates.append(min(same_type, key=lambda a: a.distance_km))

        if not candidates and state["exposed_assets"]:
            candidates = state["exposed_assets"][:2]

        if candidates:
            osrm_results = await asyncio.gather(
                *[
                    fetch_live_osrm_route(
                        incident.coordinates.latitude,
                        incident.coordinates.longitude,
                        asset.latitude,
                        asset.longitude,
                    )
                    for asset in candidates
                ]
            )
            live_routes: list[RouteOption] = []
            for idx, (asset, osrm) in enumerate(zip(candidates, osrm_results, strict=True)):
                if osrm and osrm["coordinates"]:
                    rtype = asset.asset_type.replace("_", " ")
                    live_routes.append(
                        RouteOption(
                            route_id=f"route-live-osrm-{idx}",
                            origin_label="Incident Zone",
                            destination_label=asset.name.replace(" [OSM Live]", ""),
                            node_ids=["incident", asset.asset_id],
                            coordinates=osrm["coordinates"],
                            total_distance_km=osrm["distance_km"],
                            estimated_minutes=osrm["duration_min"],
                            avoided_edges=[],
                            is_passable=True,
                            reason=f"Live OSRM road geometry to nearest {rtype}.",
                            is_simulated=False,
                        )
                    )
            if live_routes:
                routes = [*live_routes, *routes]

        scenarios = build_and_validate_scenarios(
            incident=incident,
            exposed_assets=state["exposed_assets"],
            cascades=state["cascades"],
            routes=routes,
        )
        feasible_count = sum(1 for s in scenarios if s.feasible)
        trace = await self._emit_trace(
            trace,
            agent_id=AgentRole.PLANNING.value,
            stage="Routing & Validation",
            tool_name="osrm_dijkstra_constraint_engine",
            status="completed",
            started_mono=t0,
            summary=(
                f"Computed {len(routes)} routes; validated {feasible_count}/{len(scenarios)} "
                "feasible preparedness options."
            ),
            data_source=(
                "osrm-live+dijkstra" if any(not r.is_simulated for r in routes) else "dijkstra"
            ),
        )

        await self._announce(
            incident,
            AgentRole.PLANNING,
            "done",
            f"{len(routes)} routes, {feasible_count} of {len(scenarios)} options are workable",
            started_mono=t0,
        )

        live_routes_found = any(not r.is_simulated for r in routes)
        score, basis = evidence_score(
            incident=incident,
            map_quality=1.0 if live_routes_found else 0.2 if routes else 0.0,
            weather=state["weather_context"],
        )
        plan_finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=AgentRole.PLANNING,
            finding_type=FindingType.PLANNING_VALIDATION,
            finding_summary=(
                f"Evaluated {len(routes)} emergency routes and validated "
                f"{feasible_count}/{len(scenarios)} feasible preparedness options."
            ),
            evidence_references=[],
            confidence=score,
            uncertainty=(
                f"{basis} Drive times assume open roads; check for flooding before using them."
            ),
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=all(r.is_simulated for r in routes),
        )
        return {
            "routes": routes,
            "disrupted_segments": disrupted_segments,
            "scenarios": scenarios,
            "findings": [*state["findings"], plan_finding],
            "agent_trace": trace,
        }

    async def _node_coordinate_and_propose(self, state: SwarmGraphState) -> dict:
        t0 = time.monotonic()
        incident = state["incident"]
        await self._announce(
            incident, AgentRole.COORDINATION, "running", "Combining everything into one brief"
        )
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
        trace = await self._emit_trace(
            state["agent_trace"],
            agent_id=AgentRole.COORDINATION.value,
            stage="Human Approval Gate",
            tool_name="revenue_coordination_consolidation",
            status="awaiting_human_approval",
            started_mono=t0,
            summary=(
                f"Consolidated {len(all_findings)} findings; "
                f"queued {len(approvals)} human approvals."
            ),
            data_source="langgraph-checkpoint",
        )

        await self._announce(
            incident,
            AgentRole.COORDINATION,
            "waiting",
            f"{len(approvals)} actions are ready for a person to decide",
            started_mono=t0,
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
            weather_context=state["weather_context"],
            agent_trace=trace,
            evaluation_metrics={
                "end_to_end_latency_ms": elapsed_ms,
                "capabilities_activated": len(state["tasks"]) + 4,
                "exposed_assets_in_buffer": sum(
                    1 for a in state["exposed_assets"] if a.within_hazard_buffer
                ),
                "cascade_paths_found": len(state["cascades"]),
                "feasible_options": sum(1 for s in state["scenarios"] if s.feasible),
                "live_osm_assets": sum(
                    1 for a in state["exposed_assets"] if not a.is_simulated
                ),
                "audit_completeness": "full",
            },
        )
        return {
            "findings": all_findings,
            "coordination_summary": summary,
            "approvals": approvals,
            "agent_trace": trace,
            "intelligence": intelligence,
        }

    async def run(self, incident: Incident, *, requested_by: str) -> SwarmGraphState:
        """Execute the full LangGraph orchestration workflow for a validated incident."""
        initial_state: SwarmGraphState = {
            "incident": incident,
            "requested_by": requested_by,
            "started_at_mono": time.monotonic(),
            "integrity": None,
            "weather_context": {},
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
            "agent_trace": [],
            "intelligence": None,
        }
        await ws_manager.broadcast(
            "pipeline_started",
            {
                "incident_id": str(incident.incident_id),
                "location": incident.reported_location,
                "hazard_type": incident.hazard_type.value,
            },
        )
        try:
            return await self._graph.ainvoke(initial_state)
        except Exception:
            await ws_manager.broadcast(
                "pipeline_failed", {"incident_id": str(incident.incident_id)}
            )
            raise

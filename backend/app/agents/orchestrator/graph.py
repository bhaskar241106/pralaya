"""LangGraph-powered Central Orchestrator for the PRALAYA-X agentic swarm."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentToolBoundary, SpecialistAgent
from app.agents.coordination.agent import RevenueCoordinationAgent
from app.agents.municipal.agent import MunicipalAdministrationAgent
from app.agents.public_safety.agent import HomeAndPublicSafetyAgent
from app.agents.transport.agent import TransportAndRoadsAgent
from app.agents.water_resources.agent import WaterResourcesAgent
from app.schemas.agent import AgentFinding, AgentTask
from app.schemas.approval import Approval
from app.schemas.enums import (
    AgentRole,
    Department,
    HazardType,
    SeverityLevel,
    TaskPriority,
    TaskStatus,
)
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident
from app.services.ai_provider import AIProvider, get_ai_provider


class SwarmGraphState(TypedDict):
    """Typed LangGraph execution state passed between orchestration nodes."""

    incident: Incident
    requested_by: str
    selected_departments: list[Department]
    tasks: list[AgentTask]
    findings: list[AgentFinding]
    evidence_items: list[Evidence]
    approvals: list[Approval]
    coordination_summary: str


def select_departments_for_incident(incident: Incident) -> list[Department]:
    """Central Orchestrator routing logic determining relevant specialist departments."""
    text = incident.description.lower()
    departments: list[Department] = []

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

    if not departments:
        departments.append(Department.HOME_AND_PUBLIC_SAFETY)

    # Deduplicate while preserving order
    return list(dict.fromkeys(departments))


class SwarmOrchestrator:
    """Central LangGraph orchestrator coordinating specialist agents under strict boundaries."""

    def __init__(self, ai_provider: AIProvider | None = None) -> None:
        self.ai_provider = ai_provider or get_ai_provider()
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
        self.coordinator = RevenueCoordinationAgent()
        self._graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(SwarmGraphState)
        builder.add_node("triage_and_route", self._node_triage_and_route)
        builder.add_node("run_specialists", self._node_run_specialists)
        builder.add_node("coordinate_and_propose", self._node_coordinate_and_propose)

        builder.add_edge(START, "triage_and_route")
        builder.add_edge("triage_and_route", "run_specialists")
        builder.add_edge("run_specialists", "coordinate_and_propose")
        builder.add_edge("coordinate_and_propose", END)
        return builder.compile()

    async def _node_triage_and_route(self, state: SwarmGraphState) -> dict:
        incident = state["incident"]
        departments = select_departments_for_incident(incident)
        priority = (
            TaskPriority.URGENT
            if incident.severity in {SeverityLevel.HIGH, SeverityLevel.CRITICAL}
            else TaskPriority.NORMAL
        )

        role_by_dept = {
            Department.WATER_RESOURCES: AgentRole.WATER_RESOURCES,
            Department.MUNICIPAL_ADMINISTRATION: AgentRole.MUNICIPAL,
            Department.TRANSPORT_AND_ROADS: AgentRole.TRANSPORT,
            Department.HOME_AND_PUBLIC_SAFETY: AgentRole.PUBLIC_SAFETY,
        }

        tasks = [
            AgentTask(
                incident_id=incident.incident_id,
                assigned_agent=role_by_dept[dept],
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
        incident = state["incident"]
        updated_tasks: list[AgentTask] = []
        findings: list[AgentFinding] = []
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

    async def _node_coordinate_and_propose(self, state: SwarmGraphState) -> dict:
        incident = state["incident"]
        consolidated_finding, summary, approvals = self.coordinator.consolidate(
            incident,
            state["findings"],
            requested_by=state["requested_by"],
        )
        all_findings = [*state["findings"], consolidated_finding]
        return {
            "findings": all_findings,
            "coordination_summary": summary,
            "approvals": approvals,
        }

    async def run(self, incident: Incident, *, requested_by: str) -> SwarmGraphState:
        """Execute the full LangGraph orchestration workflow for a validated incident."""
        initial_state: SwarmGraphState = {
            "incident": incident,
            "requested_by": requested_by,
            "selected_departments": [],
            "tasks": [],
            "findings": [],
            "evidence_items": [],
            "approvals": [],
            "coordination_summary": "",
        }
        return await self._graph.ainvoke(initial_state)

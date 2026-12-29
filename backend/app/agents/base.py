"""Base contracts and tool-boundary controls for PRALAYA-X specialist agents."""

from abc import ABC, abstractmethod
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from app.geospatial.spatial import find_nearby_infrastructure
from app.schemas.agent import AgentFinding, AgentTask, RecommendedAction
from app.schemas.common import GeoPoint
from app.schemas.enums import (
    AgentRole,
    ApprovalActionType,
    Department,
    FindingType,
    InformationTier,
)
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident
from app.security.sanitization import sanitize_untrusted_text
from app.services.ai_provider import AIInferenceResult, AIProvider
from app.services.assessment import evidence_score, propose_action


class AgentToolBoundary:
    """Restricted read-only toolbelt exposed to specialist agents.

    Agents never receive direct SQL sessions, filesystem write access, or
    official warning dispatch tools.
    """

    def __init__(self) -> None:
        # Per-task storage: the orchestrator is shared by incidents running at the same time.
        self._live_spatial_cache: ContextVar[list[dict[str, Any]] | None] = ContextVar(
            "live_spatial_cache", default=None
        )
        self._weather: ContextVar[dict[str, Any] | None] = ContextVar("weather", default=None)

    def set_weather_context(self, weather: dict[str, Any]) -> None:
        self._weather.set(weather)

    def weather(self) -> dict[str, Any] | None:
        return self._weather.get()

    def set_live_spatial_context(self, items: list[dict[str, Any]]) -> None:
        self._live_spatial_cache.set(items)

    def lookup_nearby_infrastructure(
        self, coordinates: GeoPoint, radius_km: float = 10.0
    ) -> list[dict[str, Any]]:
        live_items = self._live_spatial_cache.get()
        if live_items:
            return live_items
        return find_nearby_infrastructure(coordinates, radius_km=radius_km)

    def sanitize_report_text(self, text: str) -> tuple[str, list[str]]:
        return sanitize_untrusted_text(text)


@dataclass(frozen=True)
class AgentRunResult:
    finding: AgentFinding
    evidence_items: list[Evidence]


class SpecialistAgent(ABC):
    """Abstract base class for all PRALAYA-X specialist agents."""

    agent_role: AgentRole
    department: Department
    finding_type: FindingType

    def __init__(self, ai_provider: AIProvider, tools: AgentToolBoundary) -> None:
        self.ai_provider = ai_provider
        self.tools = tools

    @staticmethod
    def _brief(incident: Incident, description: str) -> str:
        hazard = incident.hazard_type.value.replace("_", " ")
        return (
            f"{description[:300]} (Location: {incident.reported_location[:100]}. "
            f"Hazard: {hazard}, severity {incident.severity.value}.)"
        )

    def _build_finding(
        self,
        incident: Incident,
        inference: AIInferenceResult,
        *,
        title: str,
        own_assets: list[dict[str, Any]],
        nearby: list[dict[str, Any]],
        evidence: Evidence,
        action_type: ApprovalActionType,
        note: str = "",
    ) -> AgentFinding:
        """Score the evidence and propose one action for this particular incident."""
        used = own_assets or nearby
        live = any(not a.get("is_simulated", True) for a in used)
        if live:
            map_quality = 1.0 if own_assets else 0.5
        else:
            map_quality = 0.2 if used else 0.0
        score, basis = evidence_score(
            incident=incident,
            map_quality=map_quality,
            weather=self.tools.weather(),
            ai_written=inference.ai_written,
        )
        return AgentFinding(
            incident_id=incident.incident_id,
            agent_id=self.agent_role,
            finding_type=self.finding_type,
            finding_summary=f"{title}: {inference.summary}",
            evidence_references=[evidence.evidence_id],
            confidence=score,
            uncertainty=f"{basis} {inference.uncertainty}{note}",
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=inference.is_simulated,
            recommended_actions=[
                RecommendedAction(
                    action_type=action_type,
                    summary=propose_action(
                        self.department, incident, own_assets, nearby, inference.action
                    ),
                    target_department=self.department,
                    requires_human_approval=True,
                )
            ],
        )

    @abstractmethod
    async def execute(self, incident: Incident, task: AgentTask) -> AgentRunResult:
        """Analyze an incident within departmental boundaries and return structured findings."""

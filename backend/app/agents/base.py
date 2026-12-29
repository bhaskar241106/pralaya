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
    EvidenceSourceType,
    FindingType,
    InformationTier,
    VerificationStatus,
)
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident
from app.security.sanitization import sanitize_untrusted_text
from app.services.ai_provider import AIInferenceResult, AIProvider
from app.services.assessment import evidence_score, propose_action
from app.services.claim_check import leave_out_unreported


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

    def _build_evidence(
        self,
        incident: Incident,
        *,
        live_source_type: EvidenceSourceType,
        live_source_ref: str,
        offline_source_ref: str,
        own_assets: list[dict[str, Any]],
        nearby: list[dict[str, Any]],
        context_label: str,
    ) -> Evidence:
        """Build external evidence strictly labeled live vs offline without fabricating sources."""
        weather = self.tools.weather() or {}
        has_live_wx = bool(weather.get("is_live"))
        used = own_assets or nearby
        has_live_osm = any(not a.get("is_simulated", True) for a in used)
        is_live = has_live_wx or has_live_osm

        asset_note = (
            f"{own_assets[0]['name']} ({own_assets[0].get('distance_km', '?')} km)"
            if own_assets
            else (
                f"No dedicated {context_label} node mapped; nearest ref "
                f"{nearby[0]['name']}"
                if nearby
                else f"No {context_label} node mapped within search radius"
            )
        )
        if is_live:
            wx_parts: list[str] = []
            if has_live_wx:
                wx_parts.append(
                    f"Open-Meteo {weather.get('temperature_c')}C, "
                    f"rain {weather.get('precipitation_mm')}mm, "
                    f"wind {weather.get('wind_speed_kmh')}km/h"
                )
                discharge = float(weather.get("river_discharge_m3s") or 0.0)
                if discharge > 0:
                    wx_parts.append(f"GloFAS river discharge {discharge} m3/s")
            if has_live_osm:
                wx_parts.append(f"OSM Overpass: {asset_note}")
            elif not wx_parts:
                wx_parts.append(asset_note)
            observation = (
                f"[LIVE TELEMETRY] {context_label} ({incident.reported_location}): "
                f"{'; '.join(wx_parts)}."
            )
            return Evidence(
                incident_id=incident.incident_id,
                source_type=live_source_type,
                source_reference=live_source_ref,
                observation=observation,
                location=incident.coordinates,
                reliability=0.78 if (has_live_wx and has_live_osm) else 0.68,
                verification_status=VerificationStatus.UNVERIFIED,
                information_tier=InformationTier.EXTERNAL_INFORMATION,
                is_simulated=False,
            )

        return Evidence(
            incident_id=incident.incident_id,
            source_type=EvidenceSourceType.SIMULATED_MOCK,
            source_reference=offline_source_ref,
            observation=(
                f"[OFFLINE REF] {context_label} ({incident.reported_location}): {asset_note}."
            ),
            location=incident.coordinates,
            reliability=0.45,
            verification_status=VerificationStatus.UNVERIFIED,
            information_tier=InformationTier.EXTERNAL_INFORMATION,
            is_simulated=True,
        )

    @staticmethod
    def _checked_note(
        incident: Incident, inference: AIInferenceResult, nearby: list[dict[str, Any]]
    ) -> str:
        """The AI's risk note without dangers nobody reported. The source tag stays in front."""
        if not inference.ai_written:
            return inference.summary
        source, tag, note = inference.summary.rpartition("] ")
        if not inference.summary.startswith("[") or "]" in source:
            source, tag, note = "", "", inference.summary
        return source + tag + leave_out_unreported(note, incident, nearby)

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
            finding_summary=f"{title}: {self._checked_note(incident, inference, nearby)}",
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

"""Base contracts and tool-boundary controls for PRALAYA-X specialist agents."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.geospatial.spatial import find_nearby_infrastructure
from app.schemas.agent import AgentFinding, AgentTask
from app.schemas.common import GeoPoint
from app.schemas.enums import AgentRole, Department, FindingType
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident
from app.security.sanitization import sanitize_untrusted_text
from app.services.ai_provider import AIProvider


class AgentToolBoundary:
    """Restricted read-only toolbelt exposed to specialist agents.

    Agents never receive direct SQL sessions, filesystem write access, or
    official warning dispatch tools.
    """

    def lookup_nearby_infrastructure(
        self, coordinates: GeoPoint, radius_km: float = 10.0
    ) -> list[dict[str, Any]]:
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

    @abstractmethod
    async def execute(self, incident: Incident, task: AgentTask) -> AgentRunResult:
        """Analyze an incident within departmental boundaries and return structured findings."""

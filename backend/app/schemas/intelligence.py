"""Algorithmic intelligence contracts: data integrity, cascade paths, routing, and planning."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.enums import ApprovalActionType, Department, IntegrityStatus


class IntegrityCheckResult(BaseModel):
    """Op 06: SHA-256, freshness, source provenance, and replay check result."""

    model_config = ConfigDict(extra="forbid")

    sha256_digest: str
    status: IntegrityStatus
    replay_detected: bool = False
    timestamp_valid: bool = True
    injection_flags: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class ExposedAsset(BaseModel):
    """Op 01: Spatial intersection output for an exposed infrastructure asset."""

    model_config = ConfigDict(extra="forbid")

    asset_id: str
    name: str
    asset_type: str
    department: str
    district: str
    latitude: float
    longitude: float
    distance_km: float
    within_hazard_buffer: bool
    is_simulated: bool = True


class CascadePath(BaseModel):
    """Op 02: Typed dependency graph BFS traversal showing potential cascade."""

    model_config = ConfigDict(extra="forbid")

    cascade_id: str
    trigger_asset_id: str
    impacted_asset_id: str
    path_node_ids: list[str]
    path_labels: list[str]
    edge_relations: list[str]
    hop_count: int = Field(..., ge=1)
    severity_note: str
    uncertainty: str


class RouteOption(BaseModel):
    """Op 03: Dijkstra shortest-path evaluation avoiding disrupted road segments."""

    model_config = ConfigDict(extra="forbid")

    route_id: str
    origin_label: str
    destination_label: str
    node_ids: list[str]
    coordinates: list[list[float]]  # [[lat, lon], ...] for Leaflet polyline
    total_distance_km: float
    estimated_minutes: float
    avoided_edges: list[str] = Field(default_factory=list)
    is_passable: bool = True
    reason: str
    is_simulated: bool = True


class ConstraintCheckResult(BaseModel):
    """Op 04: Deterministic constraint validation rule outcome."""

    model_config = ConfigDict(extra="forbid")

    constraint_name: str
    passed: bool
    detail: str


class ScenarioOption(BaseModel):
    """Op 05: Explainable, constraint-validated preparedness option (no opaque AI score)."""

    model_config = ConfigDict(extra="forbid")

    option_id: str
    rank: int = Field(..., ge=1)
    title: str
    action_type: ApprovalActionType
    target_department: Department
    feasible: bool
    estimated_response_minutes: int | None = Field(
        default=None, ge=1, description="Travel time; None when it cannot be worked out."
    )
    summary: str
    assumptions: list[str]
    resource_requirements: list[str]
    constraint_checks: list[ConstraintCheckResult]
    requires_human_approval: bool = True


class AgentTraceStep(BaseModel):
    """Real-time agent execution & tool-calling telemetry step."""

    model_config = ConfigDict(extra="forbid")

    step_index: int
    agent_id: str
    stage: str
    tool_name: str
    status: str
    latency_ms: float
    summary: str
    data_source: str


class IncidentIntelligenceSummary(BaseModel):
    """Consolidated outputs of Operations 01-07 for an analyzed incident."""

    model_config = ConfigDict(extra="forbid")

    integrity: IntegrityCheckResult
    hazard_buffer_km: float
    hazard_footprint_geojson: dict[str, Any]
    exposed_assets: list[ExposedAsset]
    cascade_paths: list[CascadePath]
    alternative_routes: list[RouteOption]
    disrupted_segments: list[list[list[float]]] = Field(default_factory=list)
    scenario_options: list[ScenarioOption]
    spoken_briefing_text: str
    weather_context: dict[str, Any] = Field(default_factory=dict)
    agent_trace: list[AgentTraceStep] = Field(default_factory=list)
    evaluation_metrics: dict[str, float | int | str] = Field(default_factory=dict)

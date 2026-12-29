"""Authentication, RBAC, voice pipeline, and workflow response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agent import AgentFinding, AgentTask
from app.schemas.approval import Approval, AuditEvent
from app.schemas.common import GeoPoint
from app.schemas.enums import Department, IncidentStatus, LanguageCode, UserRole
from app.schemas.evidence import Evidence
from app.schemas.incident import Incident
from app.schemas.intelligence import IncidentIntelligenceSummary


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=4, max_length=200)


class UserProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str
    username: str
    full_name: str
    role: UserRole
    departments: list[Department]


class TokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in_minutes: int
    user: UserProfile


class VoiceProcessRequest(BaseModel):
    """Structured request for voice/transcript pipeline testing."""

    model_config = ConfigDict(extra="forbid")
    audio_base64: str | None = Field(default=None, description="Base64-encoded PCM/WAV audio")
    sample_transcript: str | None = Field(
        default=None,
        max_length=4000,
        description="Optional text override when testing without raw audio bytes",
    )
    reported_location: str = Field(default="Krishna District Canal Corridor", max_length=500)
    coordinates: GeoPoint = Field(
        default_factory=lambda: GeoPoint(
            latitude=16.5062,
            longitude=80.6480,
            district="NTR / Krishna",
            mandal="Vijayawada Central",
        )
    )
    language_hint: LanguageCode = LanguageCode.TELUGU
    consent_to_retain_audio: bool = False


class VoicePipelineResult(BaseModel):
    """Output of the voice processing pipeline."""

    model_config = ConfigDict(extra="forbid")
    status: str
    speech_detected: bool
    vad_confidence: float = Field(..., ge=0.0, le=1.0)
    stt_confidence: float = Field(..., ge=0.0, le=1.0)
    detected_language: LanguageCode
    transcript: str
    low_confidence_warning: bool = False
    audio_retained: bool = False
    providers_used: dict[str, str]
    extracted_incident: Incident | None = None


class VoiceSynthesizeRequest(BaseModel):
    """Request to synthesize an operational briefing into speech."""

    model_config = ConfigDict(extra="forbid")
    text: str = Field(..., min_length=3, max_length=2000)
    language: LanguageCode = LanguageCode.TELUGU


class VoiceSynthesizeResponse(BaseModel):
    """Synthesized speech audio metadata + base64 bytes."""

    model_config = ConfigDict(extra="forbid")
    audio_base64: str
    content_type: str
    language: LanguageCode
    provider_name: str
    is_mock: bool


class IncidentWorkflowResponse(BaseModel):
    """Consolidated operational picture returned after swarm orchestration."""

    model_config = ConfigDict(extra="forbid")
    incident: Incident
    tasks: list[AgentTask]
    findings: list[AgentFinding]
    evidence: list[Evidence]
    approvals: list[Approval]
    coordination_summary: str
    status: IncidentStatus
    audit_events: list[AuditEvent] = Field(default_factory=list)
    executed_at: datetime
    is_simulated_workflow: bool = True
    intelligence: IncidentIntelligenceSummary | None = None


class IncidentListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[Incident]
    total: int


class IncidentDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident: Incident
    tasks: list[AgentTask]
    findings: list[AgentFinding]
    evidence: list[Evidence]
    approvals: list[Approval]
    audit_events: list[AuditEvent]
    intelligence: IncidentIntelligenceSummary | None = None


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    service: str
    version: str
    environment: str
    timestamp: datetime
    providers: dict[str, str]
    database: dict[str, str | bool]


__all__ = [
    "AuditEvent",
    "HealthResponse",
    "IncidentDetailResponse",
    "IncidentListResponse",
    "IncidentWorkflowResponse",
    "LoginRequest",
    "TokenResponse",
    "UserProfile",
    "VoicePipelineResult",
    "VoiceProcessRequest",
    "UUID",
]

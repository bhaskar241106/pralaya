"""Incident domain schemas."""

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import GeoPoint, utc_now
from app.schemas.enums import (
    DeploymentScope,
    HazardType,
    IncidentSource,
    IncidentStatus,
    InformationTier,
    LanguageCode,
    SeverityLevel,
)


class IncidentCreate(BaseModel):
    """Input payload for submitting a new incident report."""

    model_config = ConfigDict(extra="forbid")

    hazard_type: HazardType = HazardType.FLOOD
    description: str = Field(..., min_length=5, max_length=4000)
    reported_location: str = Field(..., min_length=2, max_length=500)
    coordinates: GeoPoint
    language: LanguageCode = LanguageCode.TELUGU
    source: IncidentSource = IncidentSource.CITIZEN_VOICE
    severity: SeverityLevel = SeverityLevel.MODERATE
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    affected_people: int = Field(default=0, ge=0, le=10_000_000)
    deployment_scope: DeploymentScope = DeploymentScope.DISTRICT_COMMAND

    @field_validator("description", "reported_location")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class Incident(BaseModel):
    """Canonical structured incident contract."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    incident_id: UUID = Field(default_factory=uuid4)
    hazard_type: HazardType
    description: str = Field(..., min_length=5, max_length=4000)
    reported_location: str = Field(..., min_length=2, max_length=500)
    coordinates: GeoPoint
    language: LanguageCode
    source: IncidentSource
    reported_at: datetime = Field(default_factory=utc_now)
    severity: SeverityLevel
    confidence: float = Field(..., ge=0.0, le=1.0)
    affected_people: int = Field(default=0, ge=0)
    status: IncidentStatus = IncidentStatus.REPORTED
    information_tier: InformationTier = InformationTier.CITIZEN_REPORTED
    deployment_scope: DeploymentScope = DeploymentScope.DISTRICT_COMMAND
    created_by: str | None = Field(default=None, max_length=120)

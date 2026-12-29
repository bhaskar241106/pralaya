"""Evidence provenance schema."""

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import GeoPoint, utc_now
from app.schemas.enums import EvidenceSourceType, InformationTier, VerificationStatus


class Evidence(BaseModel):
    """Traceable observation supporting situational awareness."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    evidence_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID | None = None
    source_type: EvidenceSourceType
    source_reference: str = Field(..., min_length=2, max_length=500)
    observation: str = Field(..., min_length=3, max_length=3000)
    timestamp: datetime = Field(default_factory=utc_now)
    location: GeoPoint | None = None
    reliability: float = Field(..., ge=0.0, le=1.0)
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    information_tier: InformationTier = InformationTier.EXTERNAL_INFORMATION
    is_simulated: bool = True

    @model_validator(mode="after")
    def validate_tier_vs_verification(self) -> "Evidence":
        """Simulated or agent-originated items cannot be marked VERIFIED without human sign-off."""
        if (
            self.information_tier == InformationTier.AGENT_ANALYSIS
            and self.verification_status == VerificationStatus.VERIFIED
        ):
            raise ValueError("Agent analysis cannot automatically be marked VERIFIED.")
        if self.is_simulated and self.verification_status == VerificationStatus.VERIFIED:
            raise ValueError("Simulated mock data cannot be marked VERIFIED evidence.")
        return self

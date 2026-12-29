"""Unit tests for PRALAYA-X foundation Pydantic data contracts and trust boundaries."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import (
    AgentFinding,
    AgentRole,
    Evidence,
    EvidenceSourceType,
    FindingType,
    GeoPoint,
    HazardType,
    Incident,
    IncidentSource,
    InformationTier,
    LanguageCode,
    SeverityLevel,
    VerificationStatus,
)


def test_incident_contract_defaults_and_utc_timestamp() -> None:
    incident = Incident(
        hazard_type=HazardType.FLOOD,
        description="మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది.",
        reported_location="Bandar Canal Bank, Vijayawada",
        coordinates=GeoPoint(latitude=16.5062, longitude=80.6480, district="NTR"),
        language=LanguageCode.TELUGU,
        source=IncidentSource.CITIZEN_VOICE,
        severity=SeverityLevel.HIGH,
        confidence=0.88,
        affected_people=120,
    )
    assert incident.incident_id is not None
    assert incident.reported_at.tzinfo is not None
    assert incident.information_tier == InformationTier.CITIZEN_REPORTED


def test_agent_finding_cannot_claim_verified_evidence_tier() -> None:
    with pytest.raises(ValidationError):
        AgentFinding(
            incident_id=uuid4(),
            agent_id=AgentRole.WATER_RESOURCES,
            finding_type=FindingType.HYDROLOGICAL_ASSESSMENT,
            finding_summary="Canal overflow probability is elevated.",
            confidence=0.75,
            uncertainty="Mock gauge only",
            information_tier=InformationTier.VERIFIED_EVIDENCE,
        )


def test_simulated_evidence_cannot_be_marked_verified() -> None:
    with pytest.raises(ValidationError):
        Evidence(
            source_type=EvidenceSourceType.SIMULATED_MOCK,
            source_reference="SIM-01",
            observation="Simulated observation",
            reliability=0.5,
            verification_status=VerificationStatus.VERIFIED,
            information_tier=InformationTier.EXTERNAL_INFORMATION,
            is_simulated=True,
        )

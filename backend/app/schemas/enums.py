"""Domain enumerations for PRALAYA-X data contracts."""

from enum import StrEnum


class HazardType(StrEnum):
    FLOOD = "flood"
    URBAN_WATERLOGGING = "urban_waterlogging"
    DAM_CANAL_OVERFLOW = "dam_canal_overflow"
    CYCLONE = "cyclone"
    COASTAL_SURGE = "coastal_surge"
    LANDSLIDE = "landslide"
    ROAD_DISRUPTION = "road_disruption"
    POWER_OUTAGE = "power_outage"
    PUBLIC_SAFETY = "public_safety"
    MULTI_HAZARD = "multi_hazard"
    OTHER = "other"


class LanguageCode(StrEnum):
    TELUGU = "te-IN"
    ENGLISH = "en-IN"
    TELUGU_ENGLISH_MIXED = "te-en-mixed"


class IncidentSource(StrEnum):
    CITIZEN_VOICE = "citizen_voice"
    FIELD_OFFICER = "field_officer"
    DEPARTMENT_REPORT = "department_report"
    SENSOR_FEED = "sensor_feed"
    EMERGENCY_HELPLINE = "emergency_helpline"
    SIMULATED_TEST = "simulated_test"


class SeverityLevel(StrEnum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(StrEnum):
    REPORTED = "reported"
    TRIAGED = "triaged"
    ANALYZING = "analyzing"
    AWAITING_APPROVAL = "awaiting_approval"
    COORDINATED = "coordinated"
    RESOLVED = "resolved"
    CLOSED = "closed"


class InformationTier(StrEnum):
    """Strict trust separation between raw reports, analysis, verified evidence, and decisions."""

    CITIZEN_REPORTED = "citizen_reported"
    EXTERNAL_INFORMATION = "external_information"
    AGENT_ANALYSIS = "agent_analysis"
    VERIFIED_EVIDENCE = "verified_evidence"
    OFFICIAL_DECISION = "official_decision"


class Department(StrEnum):
    CENTRAL_ORCHESTRATOR = "central_orchestrator"
    CYCLONE_INTELLIGENCE = "cyclone_intelligence"
    COASTAL_INTELLIGENCE = "coastal_intelligence"
    WATER_RESOURCES = "water_resources"
    MUNICIPAL_ADMINISTRATION = "municipal_administration"
    TRANSPORT_AND_ROADS = "transport_and_roads"
    HOME_AND_PUBLIC_SAFETY = "home_and_public_safety"
    HEALTH_INTELLIGENCE = "health_intelligence"
    ENERGY_INTELLIGENCE = "energy_intelligence"
    IMPACT_ANALYSIS = "impact_analysis"
    PLANNING_AND_VALIDATION = "planning_and_validation"
    SECURITY_INTELLIGENCE = "security_intelligence"
    REVENUE_AND_COORDINATION = "revenue_and_coordination"


class AgentRole(StrEnum):
    ORCHESTRATOR = "central_orchestrator_agent"
    CYCLONE = "cyclone_intelligence_agent"
    COASTAL = "coastal_intelligence_agent"
    WATER_RESOURCES = "water_resources_agent"
    MUNICIPAL = "municipal_administration_agent"
    TRANSPORT = "transport_and_roads_agent"
    PUBLIC_SAFETY = "home_and_public_safety_agent"
    HEALTH = "health_intelligence_agent"
    ENERGY = "energy_intelligence_agent"
    IMPACT_ANALYSIS = "impact_analysis_agent"
    PLANNING = "planning_and_validation_agent"
    SECURITY = "security_intelligence_agent"
    COORDINATION = "revenue_coordination_agent"


class TaskPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    ESCALATED = "escalated"


class FindingType(StrEnum):
    CYCLONE_CONTEXT = "cyclone_context"
    COASTAL_SURGE_CONTEXT = "coastal_surge_context"
    HYDROLOGICAL_ASSESSMENT = "hydrological_assessment"
    URBAN_DRAINAGE_IMPACT = "urban_drainage_impact"
    TRANSPORT_DISRUPTION = "transport_disruption"
    PUBLIC_SAFETY_TRIAGE = "public_safety_triage"
    HEALTH_ACCESS_RISK = "health_access_risk"
    ENERGY_INFRASTRUCTURE_RISK = "energy_infrastructure_risk"
    CASCADING_IMPACT = "cascading_impact"
    PLANNING_VALIDATION = "planning_validation"
    SECURITY_INTEGRITY = "security_integrity"
    COORDINATION_SUMMARY = "coordination_summary"


class EvidenceSourceType(StrEnum):
    CITIZEN_REPORT = "citizen_report"
    GAUGE_TELEMETRY = "gauge_telemetry"
    RAINFALL_OBSERVATION = "rainfall_observation"
    ROAD_INSPECTION = "road_inspection"
    SATELLITE_IMAGERY = "satellite_imagery"
    FIELD_VERIFICATION = "field_verification"
    SIMULATED_MOCK = "simulated_mock"


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    CORROBORATING = "corroborating"
    VERIFIED = "verified"
    DISPUTED = "disputed"
    REJECTED = "rejected"


class IntegrityStatus(StrEnum):
    ACCEPTED = "accepted"
    FLAGGED = "flagged"
    QUARANTINED = "quarantined"


class DeploymentScope(StrEnum):
    DISTRICT_COMMAND = "district_command"
    MANDAL_OFFICE = "mandal_office"
    MUNICIPAL_WARD = "municipal_ward"
    COLLEGE_CAMPUS = "college_campus"
    COOP_ENTERPRISE = "coop_enterprise"


class ApprovalActionType(StrEnum):
    ISSUE_ADVISORY = "issue_advisory"
    DISPATCH_RESPONSE_TEAM = "dispatch_response_team"
    ROAD_CLOSURE_NOTICE = "road_closure_notice"
    SHELTER_ACTIVATION = "shelter_activation"
    INTER_DEPARTMENT_COORDINATION = "inter_department_coordination"
    VERIFY_EVIDENCE = "verify_evidence"


class ApprovalDecision(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    DEFERRED = "deferred"


class UserRole(StrEnum):
    SYSTEM_ADMIN = "system_admin"
    DISTRICT_COLLECTOR = "district_collector"
    REVENUE_COORDINATOR = "revenue_coordinator"
    DEPARTMENT_OFFICER = "department_officer"
    FIELD_OPERATOR = "field_operator"
    AUDITOR = "auditor"

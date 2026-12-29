export type HazardType =
  | "flood"
  | "urban_waterlogging"
  | "dam_canal_overflow"
  | "cyclone"
  | "landslide"
  | "road_disruption"
  | "power_outage"
  | "public_safety"
  | "multi_hazard"
  | "other";

export type SeverityLevel = "low" | "moderate" | "high" | "critical";
export type LanguageCode = "te-IN" | "en-IN" | "te-en-mixed";
export type ApprovalDecision = "pending" | "approved" | "rejected" | "deferred";

export interface GeoPoint {
  latitude: number;
  longitude: number;
  accuracy_meters?: number | null;
  district?: string | null;
  mandal?: string | null;
}

export interface UserProfile {
  user_id: string;
  username: string;
  full_name: string;
  role: string;
  departments: string[];
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
  user: UserProfile;
}

export interface Incident {
  incident_id: string;
  hazard_type: HazardType;
  description: string;
  reported_location: string;
  coordinates: GeoPoint;
  language: LanguageCode;
  source: string;
  reported_at: string;
  severity: SeverityLevel;
  confidence: number;
  affected_people: number;
  status: string;
  information_tier: string;
  created_by?: string | null;
}

export interface AgentTask {
  task_id: string;
  incident_id: string;
  assigned_agent: string;
  department: string;
  task_description: string;
  priority: string;
  status: string;
  created_at: string;
}

export interface RecommendedAction {
  action_type: string;
  summary: string;
  target_department: string;
  requires_human_approval: boolean;
}

export interface AgentFinding {
  finding_id: string;
  incident_id: string;
  agent_id: string;
  finding_type: string;
  finding_summary: string;
  evidence_references: string[];
  confidence: number;
  uncertainty: string;
  information_tier: string;
  is_simulated: boolean;
  recommended_actions: RecommendedAction[];
  created_at: string;
}

export interface Evidence {
  evidence_id: string;
  incident_id?: string | null;
  source_type: string;
  source_reference: string;
  observation: string;
  timestamp: string;
  location?: GeoPoint | null;
  reliability: number;
  verification_status: string;
  information_tier: string;
  is_simulated: boolean;
}

export interface Approval {
  approval_id: string;
  incident_id: string;
  action_type: string;
  action_summary: string;
  requested_by: string;
  reviewed_by?: string | null;
  decision: ApprovalDecision;
  decision_reason?: string | null;
  timestamp: string;
}

export interface AuditEvent {
  event_id: string;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  timestamp: string;
  metadata: Record<string, unknown>;
}

export interface IncidentDetailResponse {
  incident: Incident;
  tasks: AgentTask[];
  findings: AgentFinding[];
  evidence: Evidence[];
  approvals: Approval[];
  audit_events: AuditEvent[];
}

export interface IncidentWorkflowResponse extends IncidentDetailResponse {
  coordination_summary: string;
  status: string;
  executed_at: string;
  is_simulated_workflow: boolean;
}

export interface VoicePipelineResult {
  status: string;
  speech_detected: boolean;
  vad_confidence: number;
  stt_confidence: number;
  detected_language: LanguageCode;
  transcript: string;
  low_confidence_warning: boolean;
  audio_retained: boolean;
  providers_used: Record<string, string>;
  extracted_incident?: Incident | null;
}

export interface InfrastructureAsset {
  asset_id: string;
  name: string;
  asset_type: string;
  department: string;
  district: string;
  latitude: number;
  longitude: number;
  is_simulated: boolean;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  providers: Record<string, string>;
  database: Record<string, string | boolean>;
}

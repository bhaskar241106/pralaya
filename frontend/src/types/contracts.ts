export type HazardType =
  | "flood"
  | "urban_waterlogging"
  | "dam_canal_overflow"
  | "cyclone"
  | "coastal_surge"
  | "landslide"
  | "road_disruption"
  | "power_outage"
  | "public_safety"
  | "multi_hazard"
  | "other";

export type SeverityLevel = "low" | "moderate" | "high" | "critical";
export type LanguageCode = "te-IN" | "en-IN" | "te-en-mixed";
export type ApprovalDecision = "pending" | "approved" | "rejected" | "deferred";
export type DeploymentScope =
  | "district_command"
  | "mandal_office"
  | "municipal_ward"
  | "college_campus"
  | "coop_enterprise";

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
  deployment_scope: DeploymentScope;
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

export interface IntegrityCheckResult {
  sha256_digest: string;
  status: "accepted" | "flagged" | "quarantined";
  replay_detected: boolean;
  timestamp_valid: boolean;
  injection_flags: string[];
  reasons: string[];
}

export interface ExposedAsset {
  asset_id: string;
  name: string;
  asset_type: string;
  department: string;
  district: string;
  latitude: number;
  longitude: number;
  distance_km: number;
  within_hazard_buffer: boolean;
  is_simulated: boolean;
}

export interface CascadePath {
  cascade_id: string;
  trigger_asset_id: string;
  impacted_asset_id: string;
  path_node_ids: string[];
  path_labels: string[];
  edge_relations: string[];
  hop_count: number;
  severity_note: string;
  uncertainty: string;
}

export interface RouteOption {
  route_id: string;
  origin_label: string;
  destination_label: string;
  node_ids: string[];
  coordinates: number[][];
  total_distance_km: number;
  estimated_minutes: number;
  avoided_edges: string[];
  is_passable: boolean;
  reason: string;
  is_simulated: boolean;
}

export interface ConstraintCheckResult {
  constraint_name: string;
  passed: boolean;
  detail: string;
}

export interface ScenarioOption {
  option_id: string;
  rank: number;
  title: string;
  action_type: string;
  target_department: string;
  feasible: boolean;
  estimated_response_minutes: number | null;
  summary: string;
  assumptions: string[];
  resource_requirements: string[];
  constraint_checks: ConstraintCheckResult[];
  requires_human_approval: boolean;
}

export interface AgentTraceStep {
  step_index: number;
  agent_id: string;
  stage: string;
  tool_name: string;
  status: string;
  latency_ms: number;
  summary: string;
  data_source: string;
}

export interface LiveWeatherStation {
  name: string;
  lat: number;
  lon: number;
  temperature_c: number;
  precipitation_mm: number;
  wind_speed_kmh: number;
  wind_gusts_kmh: number;
  pressure_hpa: number;
  next_3h_rain_mm: number;
  source: string;
  is_live: boolean;
}

export interface LiveHazardEvent {
  id: string;
  title: string;
  place: string;
  hazard_type: string;
  magnitude?: number | null;
  alert_level?: string;
  latitude: number;
  longitude: number;
  source: string;
}

export interface LiveFeedsResponse {
  weather_stations: LiveWeatherStation[];
  live_hazards: LiveHazardEvent[];
  ollama: { available: boolean; models: string[] };
  live_weather_enabled: boolean;
  live_osm_enabled: boolean;
}

export interface PublicTelemetryResponse {
  sector: {
    latitude: number;
    longitude: number;
    label: string;
    source: string;
  };
  point_weather: {
    temperature_c: number;
    precipitation_mm: number;
    wind_speed_kmh: number;
    wind_gusts_kmh: number;
    pressure_hpa: number;
    next_3h_rain_mm: number;
    river_discharge_m3s?: number;
    source: string;
    is_live: boolean;
  };
  live_hazards_count: number;
  live_hazards: LiveHazardEvent[];
  ollama: { available: boolean; models: string[] };
}

export interface IncidentIntelligenceSummary {
  integrity: IntegrityCheckResult;
  hazard_buffer_km: number;
  hazard_footprint_geojson: Record<string, unknown>;
  exposed_assets: ExposedAsset[];
  cascade_paths: CascadePath[];
  alternative_routes: RouteOption[];
  disrupted_segments: number[][][];
  scenario_options: ScenarioOption[];
  spoken_briefing_text: string;
  weather_context?: Record<string, string | number | boolean>;
  agent_trace?: AgentTraceStep[];
  evaluation_metrics: Record<string, string | number>;
}

export interface IncidentDetailResponse {
  incident: Incident;
  tasks: AgentTask[];
  findings: AgentFinding[];
  evidence: Evidence[];
  approvals: Approval[];
  audit_events: AuditEvent[];
  intelligence?: IncidentIntelligenceSummary | null;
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

export interface FieldVoiceReportResponse {
  incident: Incident;
  voice_status: string;
  providers_used: Record<string, string>;
  nearby_assets: ExposedAsset[];
  point_weather: Record<string, string | number | boolean>;
  acknowledgement_text: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  providers: Record<string, string>;
  database: Record<string, string | boolean>;
}

/** Conversation memory: stored by the client and returned to the server unchanged. */
export interface AssistantContext {
  incident_id?: string | null;
  unclear?: { transcript: string; confidence: number; expires_at: string } | null;
  pending?: { kind: "approval" | "send_report" | "report_location"; expires_at: string } | null;
  paused?: boolean;
}

export interface AssistantReply {
  transcript: string;
  intent: string;
  speech: string;
  speech_language: LanguageCode;
  ui_view?: "overview" | "voice" | "map" | "team" | null;
  ui_tab?: "swarm" | "cascade" | "approvals" | null;
  control?: "pause" | "resume" | "exit" | null;
  incident_id?: string | null;
  incident_location?: string | null;
  report_recorded: boolean;
  context: AssistantContext;
}

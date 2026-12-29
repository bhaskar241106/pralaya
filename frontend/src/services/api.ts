import type {
  Approval,
  ApprovalDecision,
  DeploymentScope,
  Evidence,
  FieldVoiceReportResponse,
  HealthResponse,
  Incident,
  IncidentDetailResponse,
  IncidentWorkflowResponse,
  InfrastructureAsset,
  LanguageCode,
  LiveFeedsResponse,
  PublicTelemetryResponse,
  SeverityLevel,
  TokenResponse,
  VoicePipelineResult,
} from "../types/contracts";

const SERVER_URL_KEY = "pralaya_server_origin_v1";
const envMap = (import.meta as unknown as { env?: Record<string, string> }).env || {};
const NATIVE_DEFAULT_ORIGIN = envMap.VITE_ANDROID_SERVER_URL || "http://172.20.10.5:8010";

export function isCapacitorNative(): boolean {
  if (typeof window === "undefined") return false;
  const cap = (window as unknown as { Capacitor?: { isNativePlatform?: () => boolean } })
    .Capacitor;
  return Boolean(cap?.isNativePlatform?.());
}

export function isMobileAppMode(): boolean {
  if (envMap.VITE_APP_TARGET === "mobile") return true;
  if (isCapacitorNative()) return true;
  if (typeof window !== "undefined") {
    const hash = window.location.hash.toLowerCase();
    if (hash.startsWith("#/mobile")) return true;
  }
  return false;
}

class ApiClient {
  private token: string | null = null;
  private serverOrigin: string = (() => {
    try {
      const saved = localStorage.getItem(SERVER_URL_KEY);
      if (saved) return saved;
      return isCapacitorNative() ? NATIVE_DEFAULT_ORIGIN : "";
    } catch {
      return "";
    }
  })();

  getEffectiveOrigin(): string {
    if (this.serverOrigin) return this.serverOrigin;
    return isCapacitorNative() ? NATIVE_DEFAULT_ORIGIN : "";
  }

  getDesktopAgentDownloadUrl(): string {
    return `${this.apiBase()}/agent/download`;
  }

  getMobileApkDownloadUrl(): string {
    return `${this.apiBase()}/agent/apk`;
  }

  setToken(token: string | null) {
    this.token = token;
  }

  getServerOrigin(): string {
    return this.serverOrigin;
  }

  setServerOrigin(origin: string) {
    const cleaned = origin.trim().replace(/\/+$/, "");
    this.serverOrigin = cleaned;
    try {
      if (cleaned) {
        localStorage.setItem(SERVER_URL_KEY, cleaned);
      } else {
        localStorage.removeItem(SERVER_URL_KEY);
      }
    } catch {
      // ignore storage failure
    }
  }

  private apiBase(): string {
    const origin = this.getEffectiveOrigin();
    return origin ? `${origin}/api/v1` : "/api/v1";
  }

  getWebSocketUrl(): string {
    const origin = this.getEffectiveOrigin();
    if (origin) {
      const wsBase = origin.replace(/^http/i, "ws");
      return `${wsBase}/ws/incidents`;
    }
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    return `${protocol}://${window.location.host}/ws/incidents`;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    if (!headers.has("Content-Type") && init.body) {
      headers.set("Content-Type", "application/json");
    }
    if (this.token) {
      headers.set("Authorization", `Bearer ${this.token}`);
    }

    const response = await fetch(`${this.apiBase()}${path}`, {
      ...init,
      headers,
    });

    if (!response.ok) {
      const text = await response.text();
      let detail = `HTTP ${response.status}`;
      try {
        const parsed = JSON.parse(text);
        detail = parsed.detail || parsed.error || detail;
      } catch {
        if (text) detail = text;
      }
      throw new Error(detail);
    }

    return (await response.json()) as T;
  }

  getHealth(): Promise<HealthResponse> {
    return this.request<HealthResponse>("/health");
  }

  getProviderPoolHealth(): Promise<{
    active_ai_mode: string;
    active_voice_mode: string;
    groq: { total_keys: number; ready_keys: number; circuit_open: boolean };
    sarvam: { total_keys: number; ready_keys: number; circuit_open: boolean };
  }> {
    return this.request("/health/providers");
  }

  login(username: string, password: string): Promise<TokenResponse> {
    return this.request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
  }

  listIncidents(): Promise<{ items: Incident[]; total: number }> {
    return this.request<{ items: Incident[]; total: number }>("/incidents");
  }

  getIncidentDetail(incidentId: string): Promise<IncidentDetailResponse> {
    return this.request<IncidentDetailResponse>(`/incidents/${incidentId}`);
  }

  listInfrastructure(): Promise<{ is_simulated: boolean; items: InfrastructureAsset[] }> {
    return this.request<{ is_simulated: boolean; items: InfrastructureAsset[] }>(
      "/geospatial/infrastructure"
    );
  }

  getLiveFeeds(): Promise<LiveFeedsResponse> {
    return this.request<LiveFeedsResponse>("/feeds/live");
  }

  getPublicTelemetry(lat?: number, lon?: number): Promise<PublicTelemetryResponse> {
    const qs =
      lat !== undefined && lon !== undefined ? `?lat=${lat}&lon=${lon}` : "";
    return this.request<PublicTelemetryResponse>(`/feeds/public${qs}`);
  }

  locatePlace(q: string): Promise<{
    found: boolean;
    latitude?: number;
    longitude?: number;
    display_name?: string;
    district?: string;
  }> {
    return this.request(`/geospatial/locate?q=${encodeURIComponent(q)}`);
  }

  reverseGeocode(lat: number, lon: number): Promise<{ display_name: string; district: string }> {
    return this.request<{ display_name: string; district: string }>(
      `/geospatial/reverse?lat=${lat}&lon=${lon}`
    );
  }

  processVoice(params: {
    audio_base64?: string;
    sample_transcript?: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language_hint: LanguageCode;
  }): Promise<VoicePipelineResult> {
    return this.request<VoicePipelineResult>("/voice/process", {
      method: "POST",
      body: JSON.stringify({
        audio_base64: params.audio_base64,
        sample_transcript: params.sample_transcript,
        reported_location: params.reported_location,
        coordinates: {
          latitude: params.latitude,
          longitude: params.longitude,
        },
        language_hint: params.language_hint,
        consent_to_retain_audio: false,
      }),
    });
  }

  runAutoVoiceWorkflow(params: {
    audio_base64?: string;
    sample_transcript?: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language_hint: LanguageCode;
  }): Promise<IncidentWorkflowResponse> {
    return this.request<IncidentWorkflowResponse>("/voice/auto-workflow", {
      method: "POST",
      body: JSON.stringify({
        audio_base64: params.audio_base64,
        sample_transcript: params.sample_transcript,
        reported_location: params.reported_location,
        coordinates: {
          latitude: params.latitude,
          longitude: params.longitude,
        },
        language_hint: params.language_hint,
        consent_to_retain_audio: false,
      }),
    });
  }

  submitFieldVoiceReport(params: {
    audio_base64?: string;
    sample_transcript?: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language_hint: LanguageCode;
  }): Promise<FieldVoiceReportResponse> {
    return this.request<FieldVoiceReportResponse>("/voice/field-report", {
      method: "POST",
      body: JSON.stringify({
        audio_base64: params.audio_base64,
        sample_transcript: params.sample_transcript,
        reported_location: params.reported_location,
        coordinates: {
          latitude: params.latitude,
          longitude: params.longitude,
        },
        language_hint: params.language_hint,
        consent_to_retain_audio: false,
      }),
    });
  }

  analyzeExistingIncident(incidentId: string): Promise<IncidentWorkflowResponse> {
    return this.request<IncidentWorkflowResponse>(`/incidents/${incidentId}/analyze`, {
      method: "POST",
    });
  }

  listLiveOsmAssets(lat: number, lon: number, radiusM = 4500): Promise<{
    count: number;
    source: string;
    items: InfrastructureAsset[];
  }> {
    return this.request(`/geospatial/live-assets?lat=${lat}&lon=${lon}&radius_m=${radiusM}`);
  }

  synthesizeBriefing(
    text: string,
    language: LanguageCode
  ): Promise<{ audio_base64: string; provider_name: string; is_mock: boolean }> {
    return this.request("/voice/synthesize", {
      method: "POST",
      body: JSON.stringify({ text, language }),
    });
  }

  submitIncidentWorkflow(params: {
    hazard_type: string;
    description: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language: LanguageCode;
    severity: SeverityLevel;
    affected_people: number;
    deployment_scope: DeploymentScope;
  }): Promise<IncidentWorkflowResponse> {
    return this.request<IncidentWorkflowResponse>("/incidents/workflow", {
      method: "POST",
      body: JSON.stringify({
        hazard_type: params.hazard_type,
        description: params.description,
        reported_location: params.reported_location,
        coordinates: {
          latitude: params.latitude,
          longitude: params.longitude,
        },
        language: params.language,
        source: "citizen_voice",
        severity: params.severity,
        confidence: 0.85,
        affected_people: params.affected_people,
        deployment_scope: params.deployment_scope,
      }),
    });
  }

  decideApproval(
    approvalId: string,
    decision: ApprovalDecision,
    decisionReason: string
  ): Promise<Approval> {
    return this.request<Approval>(`/approvals/${approvalId}/decision`, {
      method: "POST",
      body: JSON.stringify({
        decision,
        decision_reason: decisionReason,
      }),
    });
  }

  verifyEvidence(
    evidenceId: string,
    verificationStatus: "corroborating" | "disputed",
    note: string
  ): Promise<Evidence> {
    return this.request<Evidence>(`/evidence/${evidenceId}/verify`, {
      method: "POST",
      body: JSON.stringify({
        verification_status: verificationStatus,
        note,
      }),
    });
  }
}

export const apiClient = new ApiClient();

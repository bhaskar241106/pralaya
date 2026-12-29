import type {
  Approval,
  AssistantContext,
  AssistantReply,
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
/** Every address headquarters may have, for example on office Wi-Fi and on a phone hotspot. */
const NATIVE_ORIGINS = (envMap.VITE_ANDROID_SERVER_URL || "http://172.20.10.5:8010")
  .split(",")
  .map((origin) => origin.trim())
  .filter(Boolean);
const NATIVE_DEFAULT_ORIGIN = NATIVE_ORIGINS[0];
const FIND_SERVER_MS = 4000;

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

/** The server answered with an error. A lost connection throws a plain TypeError instead. */
/** Null tells the server the position is unknown, so it asks instead of guessing. */
function toCoordinates(latitude: number | null, longitude: number | null, accuracy?: number | null) {
  if (latitude === null || longitude === null) return null;
  return {
    latitude,
    longitude,
    accuracy_meters: accuracy == null ? null : Math.min(accuracy, 100000),
  };
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message);
  }
}

class ApiClient {
  private webToken: string | null = null;
  private mobileToken: string | null = null;
  private tokenListeners = new Set<() => void>();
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

  private inferTokenScope(token: string | null): "web" | "mobile" {
    if (isMobileAppMode()) return "mobile";
    if (token) {
      try {
        const parts = token.split(".");
        if (parts.length === 3) {
          const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
          const payload = JSON.parse(atob(base64)) as { role?: string };
          if (payload.role === "field_operator") return "mobile";
        }
      } catch {
        // ignore non-JWT token
      }
    }
    return "web";
  }

  setToken(token: string | null, scope?: "web" | "mobile") {
    const target = scope ?? this.inferTokenScope(token);
    const changed =
      target === "mobile" ? this.mobileToken !== token : this.webToken !== token;
    if (target === "mobile") {
      this.mobileToken = token;
    } else {
      this.webToken = token;
    }
    if (changed) {
      this.tokenListeners.forEach((listener) => listener());
    }
  }

  subscribeTokenChange(listener: () => void): () => void {
    this.tokenListeners.add(listener);
    return () => {
      this.tokenListeners.delete(listener);
    };
  }

  getToken(scope?: "web" | "mobile"): string | null {
    const target = scope ?? (isMobileAppMode() ? "mobile" : "web");
    return target === "mobile" ? this.mobileToken : this.webToken;
  }

  getServerOrigin(): string {
    return this.serverOrigin;
  }

  /** On a phone, use the first known address where PRALAYA-X really answers. */
  async findServer(): Promise<void> {
    if (!isCapacitorNative()) return;
    const answers = async (origin: string) => {
      const res = await fetch(`${origin}/api/v1/health`, {
        signal: AbortSignal.timeout(FIND_SERVER_MS),
      });
      if ((await res.json()).service !== "PRALAYA-X") throw new Error("Another service");
      return origin;
    };
    const current = this.getEffectiveOrigin();
    try {
      // Most of the time the address in use still works, so the others are not contacted.
      await answers(current);
    } catch {
      const others = NATIVE_ORIGINS.filter((origin) => origin !== current);
      const found = await Promise.any(others.map(answers)).catch(() => null);
      if (found) this.serverOrigin = found;
    }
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
    const origin = this.getEffectiveOrigin().replace(/\/+$/, "");
    const base = origin
      ? `${origin.replace(/^http/i, "ws")}/ws/incidents`
      : `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}/ws/incidents`;
    const token = this.getToken();
    return token ? `${base}?token=${encodeURIComponent(token)}` : base;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    if (!headers.has("Content-Type") && init.body) {
      headers.set("Content-Type", "application/json");
    }
    const activeToken = this.getToken();
    if (activeToken) {
      headers.set("Authorization", `Bearer ${activeToken}`);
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
      throw new ApiError(String(detail), response.status);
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
    latitude: number | null;
    longitude: number | null;
    accuracy?: number | null;
    language_hint: LanguageCode;
  }): Promise<FieldVoiceReportResponse> {
    return this.request<FieldVoiceReportResponse>("/voice/field-report", {
      method: "POST",
      body: JSON.stringify({
        audio_base64: params.audio_base64,
        sample_transcript: params.sample_transcript,
        reported_location: params.reported_location,
        coordinates: toCoordinates(params.latitude, params.longitude, params.accuracy),
        language_hint: params.language_hint,
        consent_to_retain_audio: false,
      }),
    });
  }

  voiceAssistant(params: {
    audio_base64?: string;
    transcript?: string;
    language_hint?: LanguageCode;
    reported_location: string;
    latitude: number | null;
    longitude: number | null;
    accuracy?: number | null;
    context: AssistantContext;
    from_offline_queue?: boolean;
    device_speaks_telugu?: boolean;
    listener_id?: string;
    attention?: number;
  }): Promise<AssistantReply> {
    const { latitude, longitude, accuracy, ...rest } = params;
    return this.request<AssistantReply>("/voice/assistant", {
      method: "POST",
      body: JSON.stringify({ ...rest, coordinates: toCoordinates(latitude, longitude, accuracy) }),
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

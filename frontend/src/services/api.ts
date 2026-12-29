import type {
  Approval,
  ApprovalDecision,
  DeploymentScope,
  HealthResponse,
  Incident,
  IncidentDetailResponse,
  IncidentWorkflowResponse,
  InfrastructureAsset,
  LanguageCode,
  SeverityLevel,
  TokenResponse,
  VoicePipelineResult,
} from "../types/contracts";

const API_BASE = "/api/v1";

class ApiClient {
  private token: string | null = null;

  setToken(token: string | null) {
    this.token = token;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    if (!headers.has("Content-Type") && init.body) {
      headers.set("Content-Type", "application/json");
    }
    if (this.token) {
      headers.set("Authorization", `Bearer ${this.token}`);
    }

    const response = await fetch(`${API_BASE}${path}`, {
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
          district: "NTR / Krishna",
          mandal: "Vijayawada Central",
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
          district: "NTR / Krishna",
          mandal: "Vijayawada Central",
        },
        language_hint: params.language_hint,
        consent_to_retain_audio: false,
      }),
    });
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
          district: "NTR / Krishna",
          mandal: "Vijayawada Central",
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
}

export const apiClient = new ApiClient();

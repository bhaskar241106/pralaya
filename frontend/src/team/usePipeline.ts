import { useCallback, useState } from "react";
import { PIPELINE } from "./heroes";
import type { Approval, IncidentDetailResponse } from "../types/contracts";

export type AgentState = "idle" | "running" | "done" | "failed" | "waiting" | "skipped";

export interface AgentStatus {
  state: AgentState;
  message: string;
  startedAt?: number;
  latencyMs?: number | null;
  /** What it is looking at, which AI it is using, and its reply as it is being written. */
  reading?: string[];
  model?: string;
  draft?: string;
  /** Its result: the action it proposes and how much evidence backs it (0 to 1). */
  action?: string | null;
  confidence?: number | null;
}

export interface PipelineLogEntry {
  key: number;
  agentId: string;
  state: AgentState;
  message: string;
  latencyMs?: number | null;
}

export interface Pipeline {
  incidentId: string | null;
  place: string;
  hazard: string;
  phase: "ready" | "running" | "finished" | "failed";
  agents: Record<string, AgentStatus>;
  /** The agent that reported last. */
  activeId: string | null;
  log: PipelineLogEntry[];
  pending: number;
  approved: number;
}

const COORDINATOR = "revenue_coordination_agent";
const SPECIALISTS = PIPELINE.find((stage) => stage.title === "Assess")!.agents;

const EMPTY: Pipeline = {
  incidentId: null,
  place: "",
  hazard: "",
  phase: "ready",
  agents: {},
  activeId: null,
  log: [],
  pending: 0,
  approved: 0,
};

let logKey = 0;

function markSkipped(agents: Record<string, AgentStatus>, selected: string[]) {
  const next = { ...agents };
  SPECIALISTS.filter((id) => !selected.includes(id)).forEach((id) => {
    next[id] = { state: "skipped", message: "Not needed for this hazard" };
  });
  return next;
}

function countDecisions(approvals: Approval[]) {
  return {
    pending: approvals.filter((a) => a.decision === "pending").length,
    approved: approvals.filter((a) => a.decision === "approved").length,
  };
}

/** Rebuild a finished run from what the server stored. */
function fromDetail(detail: IncidentDetailResponse): Pipeline {
  const trace = detail.intelligence?.agent_trace ?? [];
  const agents: Record<string, AgentStatus> = {};
  trace.forEach((step) => {
    const before = agents[step.agent_id];
    agents[step.agent_id] = {
      state: step.status === "failed" ? "failed" : "done",
      message: step.summary,
      latencyMs: (before?.latencyMs ?? 0) + step.latency_ms,
    };
  });
  const counts = countDecisions(detail.approvals);
  if (agents[COORDINATOR] && counts.pending) agents[COORDINATOR].state = "waiting";
  return {
    incidentId: detail.incident.incident_id,
    place: detail.incident.reported_location,
    hazard: detail.incident.hazard_type,
    phase: trace.length ? "finished" : "ready",
    agents: trace.length ? markSkipped(agents, Object.keys(agents)) : agents,
    activeId: trace.length ? trace[trace.length - 1].agent_id : null,
    log: trace.map((step) => ({
      key: (logKey += 1),
      agentId: step.agent_id,
      state: step.status === "failed" ? "failed" : "done",
      message: step.summary,
      latencyMs: step.latency_ms,
    })),
    ...counts,
  };
}

export function usePipeline() {
  const [pipeline, setPipeline] = useState<Pipeline>(EMPTY);

  const onEvent = useCallback((event: string, payload: Record<string, unknown>) => {
    const incidentId = String(payload.incident_id ?? "");
    setPipeline((prev) => {
      if (event === "pipeline_started") {
        // Two reports at once: keep showing the one already on stage.
        if (prev.phase === "running" && prev.incidentId !== incidentId) return prev;
        return {
          ...EMPTY,
          incidentId,
          place: String(payload.location ?? ""),
          hazard: String(payload.hazard_type ?? ""),
          phase: "running",
        };
      }
      if (prev.incidentId !== incidentId) return prev;

      if (event === "agent_status") {
        const agentId = String(payload.agent_id);
        const state = payload.state as AgentState;
        const message = String(payload.message ?? "");
        const latencyMs = payload.latency_ms as number | null;
        const before = prev.agents[agentId];
        let agents: Record<string, AgentStatus> = {
          ...prev.agents,
          [agentId]: {
            ...before,
            state,
            message,
            latencyMs,
            // age_ms: this page opened part-way through and is catching up
            startedAt:
              before?.state === "running"
                ? before.startedAt
                : Date.now() - Number(payload.age_ms ?? 0),
            action: (payload.action as string | null | undefined) ?? before?.action,
            confidence: (payload.confidence as number | undefined) ?? before?.confidence,
          },
        };
        if (Array.isArray(payload.selected)) agents = markSkipped(agents, payload.selected);
        return {
          ...prev,
          agents,
          activeId: agentId,
          log: [...prev.log, { key: (logKey += 1), agentId, state, message, latencyMs }],
        };
      }
      if (event === "agent_activity") {
        const agentId = String(payload.agent_id);
        const before = prev.agents[agentId];
        if (!before) return prev;
        const reading = Array.isArray(payload.reading) ? payload.reading.map(String) : undefined;
        const model = typeof payload.model === "string" ? payload.model : undefined;
        const agents = {
          ...prev.agents,
          [agentId]: {
            ...before,
            reading: reading ?? before.reading,
            model: model ?? before.model,
            draft: typeof payload.text === "string" ? payload.text : before.draft,
          },
        };
        const note = reading?.length
          ? `Reading ${reading.join("; ")}`
          : model && model !== before.model
            ? `Using ${model}`
            : null;
        const log = note
          ? [...prev.log, { key: (logKey += 1), agentId, state: "running" as const, message: note }]
          : prev.log;
        return { ...prev, agents, log };
      }
      if (event === "incident_analyzed") return { ...prev, phase: "finished" };
      if (event === "pipeline_failed") {
        const agents = Object.fromEntries(
          Object.entries(prev.agents).map(([id, a]) => [
            id,
            a.state === "running" ? { ...a, state: "failed" as const, message: "Stopped by an error" } : a,
          ])
        );
        return { ...prev, agents, phase: "failed" };
      }
      return prev;
    });
  }, []);

  /** Fill in from the server: opening an old incident, or a message missed on the way. */
  const load = useCallback((detail: IncidentDetailResponse) => {
    setPipeline((prev) => {
      const id = detail.incident.incident_id;
      if (prev.phase === "running") return prev;
      if (prev.incidentId === id && prev.log.length) {
        const counts = countDecisions(detail.approvals);
        const lead = prev.agents[COORDINATOR];
        const agents =
          lead && !counts.pending
            ? { ...prev.agents, [COORDINATOR]: { ...lead, state: "done" as const } }
            : prev.agents;
        return { ...prev, ...counts, agents };
      }
      return fromDetail(detail);
    });
  }, []);

  return { pipeline, onEvent, load };
}

import { Bot, CheckCircle2, Cpu, Loader2, ShieldCheck, Terminal } from "lucide-react";
import type { AgentFinding, AgentTraceStep } from "../types/contracts";

interface AgentSwarmVisualizerProps {
  running: boolean;
  liveTrace: AgentTraceStep[];
  findings: AgentFinding[];
}

const SWARM_ROSTER = [
  { id: "central_orchestrator_agent", label: "Orchestrator", role: "LangGraph Router" },
  { id: "security_intelligence_agent", label: "Security", role: "SHA-256 & Replay" },
  { id: "cyclone_intelligence_agent", label: "Cyclone", role: "Wind & Track" },
  { id: "coastal_intelligence_agent", label: "Coastal", role: "Surge & Tide" },
  { id: "water_resources_agent", label: "Water", role: "Rivers & Canals" },
  { id: "municipal_administration_agent", label: "Municipal", role: "Drains & Shelters" },
  { id: "transport_and_roads_agent", label: "Transport", role: "Roads & Bridges" },
  { id: "home_and_public_safety_agent", label: "Public Safety", role: "Rescue & Police" },
  { id: "health_intelligence_agent", label: "Health", role: "Hospitals & EMS" },
  { id: "energy_intelligence_agent", label: "Energy", role: "132kV Substations" },
  { id: "impact_analysis_agent", label: "Impact BFS", role: "Cascade Graph" },
  { id: "planning_and_validation_agent", label: "Planner", role: "OSRM + Dijkstra" },
];

export function AgentSwarmVisualizer({
  running,
  liveTrace,
  findings,
}: AgentSwarmVisualizerProps) {
  const activeAgentIds = new Set(liveTrace.map((t) => t.agent_id));
  const findingByAgent = new Map(findings.map((f) => [f.agent_id, f]));

  const activeCount = SWARM_ROSTER.filter(
    (agent) => activeAgentIds.has(agent.id) || findingByAgent.has(agent.id)
  ).length;

  return (
    <div className="swarm-panel">
      {/* Agent Swarm Constellation Grid */}
      <div className="swarm-section-head">
        <span>
          <Cpu size={14} /> 12-Capability Agent Swarm Matrix
        </span>
        <span className={`badge ${running ? "badge-amber" : "badge-green"}`}>
          {running ? "EXECUTING SWARM..." : `${activeCount}/12 CAPABILITIES ACTIVE`}
        </span>
      </div>

      <div className="swarm-grid">
        {SWARM_ROSTER.map((agent) => {
          const traceSteps = liveTrace.filter((t) => t.agent_id === agent.id);
          const finding = findingByAgent.get(agent.id);
          const isDone = traceSteps.length > 0 || Boolean(finding);
          const isWorking = running && !isDone && agent.id === "central_orchestrator_agent";
          const lastStep = traceSteps[traceSteps.length - 1];

          return (
            <div
              key={agent.id}
              className={`agent-node ${isDone ? "done" : ""} ${isWorking ? "working" : ""}`}
            >
              <div className="agent-node-top">
                <span className="agent-node-name">
                  {isWorking ? (
                    <Loader2 size={12} className="spin" />
                  ) : isDone ? (
                    <CheckCircle2 size={12} />
                  ) : (
                    <Bot size={12} />
                  )}
                  {agent.label}
                </span>
                {lastStep && <span className="agent-latency">{lastStep.latency_ms}ms</span>}
              </div>
              <div className="agent-node-role">{agent.role}</div>
              {finding && (
                <div className="agent-node-snippet" title={finding.finding_summary}>
                  {finding.finding_summary}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Live Tool-Calling Execution Terminal */}
      <div className="swarm-section-head" style={{ marginTop: "0.75rem" }}>
        <span>
          <Terminal size={14} /> Real-Time Agent Tool Execution Trace
        </span>
        <span className="muted">{liveTrace.length} tool calls</span>
      </div>

      <div className="trace-console">
        {liveTrace.length === 0 ? (
          <div className="trace-empty">
            Click anywhere on the map or tap the Voice Orb below to watch agents execute live
            Open-Meteo, OpenStreetMap Overpass, OSRM, BFS, and Dijkstra tools in real time.
          </div>
        ) : (
          liveTrace.map((step) => (
            <div key={`${step.step_index}-${step.tool_name}`} className="trace-line">
              <div className="trace-line-head">
                <span className="trace-step-num">#{step.step_index}</span>
                <span className="trace-tool">{step.tool_name}</span>
                <span className="trace-source">{step.data_source}</span>
                <span className="trace-ms">{step.latency_ms} ms</span>
              </div>
              <div className="trace-summary">{step.summary}</div>
            </div>
          ))
        )}
      </div>

      {/* Security Guardrail Footer */}
      <div className="swarm-guard-banner">
        <ShieldCheck size={14} />
        <span>
          Agents execute read-only geospatial & weather tools. All official actions remain gated
          behind human approval.
        </span>
      </div>
    </div>
  );
}

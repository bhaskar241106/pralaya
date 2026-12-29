import { useCallback, useEffect, useRef, useState } from "react";
import { TopBarNav, type AppView } from "../components/TopBarNav";
import { VoiceDock } from "../components/VoiceDock";
import { HeroStage } from "../team/HeroStage";
import { HEROES, PIPELINE } from "../team/heroes";
import type { AgentState, AgentStatus, Pipeline } from "../team/usePipeline";
import type { UserProfile } from "../types/contracts";
import type { VoiceAssistantState } from "../voice/useVoiceAssistant";
import "../styles/team.css";

const STATE_LABEL: Record<AgentState, string> = {
  idle: "Ready",
  running: "Working",
  done: "Done",
  failed: "Failed",
  waiting: "Needs you",
  skipped: "Not needed",
};

/** Drop the "Department (source): [MODEL]" heading; the full text stays in the step list. */
const plain = (message: string) => message.replace(/^.*?\[[^\]]+\]\s*/, "") || message;

const seconds = (ms: number) => `${(ms / 1000).toFixed(1)}s`;

/** Counts up while an agent works. */
function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(timer);
  }, []);
  return <>{seconds(Math.max(0, now - since))}</>;
}

function HeroCard({ agentId, status }: { agentId: string; status?: AgentStatus }) {
  const hero = HEROES[agentId];
  const state = status?.state ?? "idle";
  return (
    <li className={`hero-card ${state}`}>
      <div className="hero-slot" data-hero={agentId} />
      <div className="hero-info">
        <strong className="hero-name">{hero.name}</strong>
        <span className="hero-role">{hero.role}</span>
        <span className="hero-state">
          {STATE_LABEL[state]}{" "}
          {state === "running" && status?.startedAt ? (
            <Elapsed since={status.startedAt} />
          ) : (
            state !== "waiting" && status?.latencyMs != null && seconds(status.latencyMs)
          )}
        </span>
        <p className="hero-message">{status?.message ? plain(status.message) : hero.duty}</p>
      </div>
    </li>
  );
}

/** The part of an AI reply under one heading, while it may still be half written. */
function draftPart(draft: string, heading: "ACTION" | "RISK"): string {
  const text = draft.replace(/\*\*/g, "");
  const start = text.search(new RegExp(`${heading}\\s*:`, "i"));
  if (start < 0) return "";
  const body = text.slice(start).replace(/^\w+\s*:\s*/, "");
  return (heading === "ACTION" ? body.split(/\n|RISK\s*:/i)[0] : body).trim();
}

/** Follows whichever agent is at work: what it reads, which AI it uses, what it is writing. */
function LiveNow({ pipeline }: { pipeline: Pipeline }) {
  const id = pipeline.activeId;
  const status = id ? pipeline.agents[id] : undefined;
  if (!id || !status || !HEROES[id]) return null;
  const hero = HEROES[id];
  const running = status.state === "running";
  const draft = status.draft ?? "";
  const action = running ? draftPart(draft, "ACTION") : (status.action ?? "");
  const risk = draftPart(draft, "RISK") || (draft && !action ? draft : "");
  return (
    <section className={`live-now ${status.state}`} aria-label="Live now">
      <div className="live-figure" data-hero={id} />
      <div className="live-body">
        <h2>
          {hero.name} <span className="hero-role">{hero.role}</span>
        </h2>
        <p className="live-state">
          {STATE_LABEL[status.state]}{" "}
          {running && status.startedAt ? (
            <Elapsed since={status.startedAt} />
          ) : (
            status.state !== "waiting" && status.latencyMs != null && seconds(status.latencyMs)
          )}
          {status.model && <span> with {status.model}</span>}
        </p>
        <p className="live-doing">{running && status.model && !draft
            ? "Waiting for the AI to start writing"
            : running || !draft
              ? plain(status.message)
              : "Finished"}</p>
        {Boolean(status.reading?.length) && (
          <div className="live-row">
            <h3>Reading</h3>
            <ul>
              {status.reading!.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        )}
        {(action || risk) && (
          <div className={`live-row${running ? " writing" : ""}`}>
            <h3>{running ? "Writing" : "Proposes"}</h3>
            <div>
              {action && <p className="live-action">{action}</p>}
              {risk && <p>{risk}</p>}
            </div>
          </div>
        )}
        {!running && status.confidence != null && (
          <div className="live-row">
            <h3>Evidence</h3>
            <p>{Math.round(status.confidence * 100)}%, not yet checked by an official</p>
          </div>
        )}
      </div>
    </section>
  );
}

function headline(pipeline: Pipeline): string {
  const place = pipeline.place.split(",")[0];
  const working = Object.entries(pipeline.agents).find(([, a]) => a.state === "running");
  if (pipeline.phase === "running") {
    return working ? `${HEROES[working[0]]?.name} is on it` : "The team is assembling";
  }
  if (pipeline.phase === "failed") return "The assessment stopped with an error";
  if (pipeline.phase === "finished") {
    const failed = Object.values(pipeline.agents).filter((a) => a.state === "failed").length;
    return failed ? `Finished, but ${failed} could not report` : `Assessment ready for ${place}`;
  }
  return "Your hero team is standing by";
}

interface TeamPageProps {
  user: UserProfile | null;
  assistant: VoiceAssistantState;
  pipeline: Pipeline;
  /** The live link to the server is open. */
  live: boolean;
  activeIncidentLabel?: string | null;
  onNavigate: (view: AppView) => void;
  onLogout?: () => void;
}

export function TeamPage({
  user,
  assistant,
  pipeline,
  live,
  activeIncidentLabel,
  onNavigate,
  onLogout,
}: TeamPageProps) {
  const stateOf = useCallback(
    (id: string): AgentState => pipeline.agents[id]?.state ?? "idle",
    [pipeline]
  );
  const logRef = useRef<HTMLOListElement | null>(null);
  useEffect(() => {
    // Keep the newest step in view inside the list, without moving the page.
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [pipeline.log.length]);

  const finished = Object.values(pipeline.agents).filter((a) =>
    ["done", "waiting"].includes(a.state)
  ).length;
  const needed = Object.keys(HEROES).filter((id) => stateOf(id) !== "skipped").length;
  const you: AgentState = pipeline.pending
    ? "waiting"
    : pipeline.phase === "finished"
      ? "done"
      : "idle";

  return (
    <div className="team-shell">
      <TopBarNav
        activeView="team"
        user={user}
        activeIncidentLabel={activeIncidentLabel}
        variant="floating"
        onNavigate={onNavigate}
        onLogout={onLogout}
      />
      <HeroStage stateOf={stateOf} />

      <main className="team-main">
        <p className={`live-link ${live ? "on" : "off"}`} role="status">
          {live ? "Live" : user ? "Reconnecting to the server" : "Not connected. Wake me to sign in"}
        </p>
        <header className="team-head">
          <h1 aria-live="polite">{headline(pipeline)}</h1>
          <p>
            {pipeline.phase === "ready"
              ? "Describe a hazard, say “confirm”, and watch each hero take its part."
              : `${pipeline.hazard.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())} near ${pipeline.place.split(",")[0]}. ${finished} of ${needed} finished.`}
          </p>
          <progress className="team-progress" value={finished} max={needed}>
            {finished} of {needed}
          </progress>
        </header>

        <LiveNow pipeline={pipeline} />

        <div className="team-flow">
          {PIPELINE.map((stage) => (
            <section key={stage.title} className={`team-stage stage-${stage.title.toLowerCase()}`}>
              <h2>{stage.title}</h2>
              <ul>
                {stage.agents.map((id) => (
                  <HeroCard key={id} agentId={id} status={pipeline.agents[id]} />
                ))}
                {stage.title === "Plan" && (
                  <li className={`hero-card you-card ${you}`}>
                    <div className="hero-info">
                      <strong className="hero-name">You</strong>
                      <span className="hero-role">The final decision</span>
                      <p className="hero-message">
                        {pipeline.pending
                          ? `${pipeline.pending} waiting. Say “what is pending”, then “approve” and “confirm”.`
                          : pipeline.phase === "finished"
                            ? `All decided. ${pipeline.approved} approved.`
                            : "Nothing goes ahead without your word."}
                      </p>
                    </div>
                  </li>
                )}
              </ul>
            </section>
          ))}
        </div>

        {pipeline.log.length > 0 && (
          <section className="team-log">
            <h2>Every step</h2>
            <ol ref={logRef} tabIndex={0} aria-label="Every step">
              {pipeline.log.map((entry) => (
                <li key={entry.key} className={entry.state}>
                  <strong>{HEROES[entry.agentId]?.name ?? entry.agentId}</strong>
                  <span>{entry.message}</span>
                  <span className="team-log-time">
                    {entry.latencyMs != null ? seconds(entry.latencyMs) : STATE_LABEL[entry.state]}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        )}
      </main>
      <VoiceDock assistant={assistant} />
    </div>
  );
}

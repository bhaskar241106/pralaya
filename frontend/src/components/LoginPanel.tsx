import { useState, type FormEvent } from "react";
import { Mic, Server, ShieldCheck } from "lucide-react";
import { apiClient } from "../services/api";

interface LoginPanelProps {
  onLogin: (username: string, password: string) => Promise<void>;
  onQuickVoice?: () => void;
}

export function LoginPanel({ onLogin, onQuickVoice }: LoginPanelProps) {
  const [username, setUsername] = useState("collector.ntr");
  const [password, setPassword] = useState("PralayaDev!2026");
  const [serverOrigin, setServerOrigin] = useState(apiClient.getServerOrigin());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      apiClient.setServerOrigin(serverOrigin);
      await onLogin(username, password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-wrapper">
      <div className="login-card">
        <div className="login-head">
          <div className="row-between">
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <span className="topbar-brand-mark">P</span>
              <span style={{ fontWeight: 800, letterSpacing: "0.02em" }}>PRALAYA-X</span>
            </div>
            <span className="badge badge-amber">APSDMA Decision Support</span>
          </div>
          <h1
            style={{
              margin: "0.9rem 0 0.25rem",
              fontSize: "1.3rem",
              fontFamily: "var(--font-display)",
            }}
          >
            Disaster Intelligence Command
          </h1>
          <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--text-secondary)" }}>
            Voice-first multi-agent cascade reasoning with human approval
          </p>
        </div>

        <form className="panel-body" onSubmit={handleSubmit}>
          <div className="alert-banner alert-info">
            Operator demo credentials prefilled (<code>collector.ntr</code>). Leave Server
            URL blank on desktop; on mobile enter <code>http://&lt;PC-IP&gt;:8010</code>.
          </div>

          {error && <div className="alert-banner alert-error">{error}</div>}

          <label className="form-label">
            <span>
              <Server size={13} style={{ verticalAlign: "text-bottom" }} /> Backend Server URL
              (Optional for LAN / Mobile)
            </span>
            <input
              className="input"
              placeholder="Leave blank on desktop"
              value={serverOrigin}
              onChange={(e) => setServerOrigin(e.target.value)}
            />
          </label>

          <label className="form-label">
            Official Username
            <input
              className="input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
          </label>

          <label className="form-label">
            Password
            <input
              className="input"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>

          <div style={{ display: "flex", gap: "0.55rem", flexWrap: "wrap", marginTop: "0.25rem" }}>
            <button
              type="submit"
              className="btn btn-primary"
              style={{ flex: 1, padding: "0.68rem 1rem", fontSize: "0.86rem" }}
              disabled={loading}
            >
              <ShieldCheck size={16} /> {loading ? "Signing In..." : "Open Command Console"}
            </button>

            {onQuickVoice && (
              <button
                type="button"
                className="btn btn-secondary"
                style={{ padding: "0.68rem 0.95rem", fontSize: "0.82rem" }}
                onClick={onQuickVoice}
              >
                <Mic size={15} /> Voice Agent
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}

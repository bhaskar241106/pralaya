import { useState, type FormEvent } from "react";
import { ShieldCheck } from "lucide-react";

interface LoginPanelProps {
  onLogin: (username: string, password: string) => Promise<void>;
}

export function LoginPanel({ onLogin }: LoginPanelProps) {
  const [username, setUsername] = useState("collector.ntr");
  const [password, setPassword] = useState("PralayaDev!2026");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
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
        <div
          style={{
            background: "#0f1e36",
            color: "#f8fafc",
            padding: "1.25rem",
            borderBottom: "2px solid #243b61",
          }}
        >
          <div className="row-between">
            <span className="brand-badge">PRALAYA-X</span>
            <span className="muted" style={{ color: "#bae6fd" }}>
              FOUNDATION v0.1
            </span>
          </div>
          <h1 style={{ margin: "0.65rem 0 0.2rem", fontSize: "1.15rem" }}>
            Disaster Intelligence Operations Console
          </h1>
          <p style={{ margin: 0, fontSize: "0.8rem", color: "#cbd5e1" }}>
            Authorised personnel sign-in (RBAC & Audit Enforced)
          </p>
        </div>

        <form className="panel-body" onSubmit={handleSubmit}>
          <div className="alert-banner alert-info">
            Local demo credentials prefilled for Milestone 1 verification (
            <code>collector.ntr</code>).
          </div>

          {error && <div className="alert-banner alert-error">{error}</div>}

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

          <button type="submit" className="btn btn-primary" disabled={loading}>
            <ShieldCheck size={16} /> {loading ? "Authenticating..." : "Sign In to Console"}
          </button>
        </form>
      </div>
    </div>
  );
}

import { Download, Globe2, LogOut, Mic, Radar, Radio, Users } from "lucide-react";
import { apiClient } from "../services/api";
import type { UserProfile } from "../types/contracts";

export type AppView = "landing" | "voice" | "team" | "console";

interface TopBarNavProps {
  activeView: AppView;
  user: UserProfile | null;
  activeIncidentLabel?: string | null;
  variant?: "floating" | "docked";
  onNavigate: (view: AppView) => void;
  onLogout?: () => void;
}

export function TopBarNav({
  activeView,
  user,
  activeIncidentLabel,
  variant = "floating",
  onNavigate,
  onLogout,
}: TopBarNavProps) {
  const downloadDesktopAgent = () => {
    window.location.href = apiClient.getDesktopAgentDownloadUrl();
  };

  return (
    <header className={`pralaya-topbar ${variant}`}>
      <button
        type="button"
        className="topbar-brand"
        onClick={() => onNavigate("landing")}
        title="Return to Orbital Globe Story"
      >
        <span className="topbar-brand-mark">P</span>
        <span className="topbar-brand-text">
          <strong>PRALAYA-X</strong>
          <small>ప్రళయ-X · AP SWARM</small>
        </span>
      </button>

      <nav className="topbar-nav" aria-label="Primary Platform Navigation">
        <button
          type="button"
          className={`topbar-tab ${activeView === "landing" ? "active" : ""}`}
          onClick={() => onNavigate("landing")}
        >
          <Globe2 size={14} />
          <span>Overview</span>
        </button>

        <button
          type="button"
          className={`topbar-tab ${activeView === "voice" ? "active" : ""}`}
          onClick={() => onNavigate("voice")}
        >
          <Mic size={14} />
          <span>Voice Agent</span>
        </button>

        <button
          type="button"
          className={`topbar-tab ${activeView === "team" ? "active" : ""}`}
          onClick={() => onNavigate("team")}
        >
          <Users size={14} />
          <span>Hero Team</span>
        </button>

        <button
          type="button"
          className={`topbar-tab ${activeView === "console" ? "active" : ""}`}
          onClick={() => onNavigate("console")}
        >
          <Radar size={14} />
          <span>Command Map</span>
          {activeIncidentLabel && <span className="topbar-live-dot" title={activeIncidentLabel} />}
        </button>
      </nav>

      <div className="topbar-actions">
        <button
          type="button"
          className="topbar-ghost-btn"
          onClick={downloadDesktopAgent}
          title="Download standalone Windows Voice Agent (.zip)"
        >
          <Download size={13} />
          <span className="hide-sm">Desktop App</span>
        </button>

        {activeView !== "voice" ? (
          <button
            type="button"
            className="topbar-cta-ring"
            onClick={() => onNavigate("voice")}
          >
            <span className="topbar-cta-inner">
              <Radio size={13} /> Speak Hazard
            </span>
          </button>
        ) : (
          <button
            type="button"
            className="topbar-cta-ring"
            onClick={() => onNavigate("console")}
          >
            <span className="topbar-cta-inner">
              <Radar size={13} /> Open Map
            </span>
          </button>
        )}

        {user && onLogout && (
          <button
            type="button"
            className="topbar-ghost-btn topbar-logout"
            onClick={onLogout}
            title={`Signed in as ${user.full_name} (${user.role})`}
          >
            <LogOut size={13} />
            <span className="hide-sm">Sign Out</span>
          </button>
        )}
      </div>
    </header>
  );
}

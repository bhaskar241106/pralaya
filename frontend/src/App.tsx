import { useCallback, useEffect, useState } from "react";
import { LoginPanel } from "./components/LoginPanel";
import { TopBarNav, type AppView } from "./components/TopBarNav";
import { DashboardPage } from "./pages/DashboardPage";
import { LandingPage } from "./pages/LandingPage";
import { MobileFieldApp } from "./pages/MobileFieldApp";
import { VoiceAgentPage } from "./pages/VoiceAgentPage";
import { apiClient, isMobileAppMode } from "./services/api";
import type { UserProfile } from "./types/contracts";

const TOKEN_STORAGE_KEY = "pralaya_auth_token_v1";
const USER_STORAGE_KEY = "pralaya_auth_user_v1";

function parseHashView(): AppView {
  if (typeof window === "undefined") return "landing";
  const raw = window.location.hash.replace(/^#\/?/, "").trim().toLowerCase();
  if (raw === "voice" || raw.startsWith("voice/")) return "voice";
  if (raw === "command-centre" || raw === "console" || raw.startsWith("command")) {
    return "console";
  }
  return "landing";
}

function viewToHash(view: AppView): string {
  if (view === "voice") return "#/voice";
  if (view === "console") return "#/command-centre";
  return "#/";
}

function readStoredSession(): { user: UserProfile | null; token: string | null } {
  try {
    const token = sessionStorage.getItem(TOKEN_STORAGE_KEY);
    const rawUser = sessionStorage.getItem(USER_STORAGE_KEY);
    if (token && rawUser) {
      const user = JSON.parse(rawUser) as UserProfile;
      apiClient.setToken(token);
      return { user, token };
    }
  } catch {
    // ignore storage parse failure
  }
  return { user: null, token: null };
}

export function App() {
  const [mobileMode, setMobileMode] = useState<boolean>(isMobileAppMode);
  const [initialSession] = useState(readStoredSession);
  const [view, setView] = useState<AppView>(parseHashView);
  const [user, setUser] = useState<UserProfile | null>(initialSession.user);
  const [activeIncidentId, setActiveIncidentId] = useState<string | null>(null);
  const [activeIncidentLabel, setActiveIncidentLabel] = useState<string | null>(null);

  const navigate = useCallback((next: AppView) => {
    setMobileMode(false);
    setView(next);
    const nextHash = viewToHash(next);
    if (window.location.hash !== nextHash) {
      window.location.hash = nextHash;
    }
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
  }, []);

  useEffect(() => {
    const onHashChange = () => {
      setMobileMode(isMobileAppMode());
      setView(parseHashView());
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  if (mobileMode) {
    return <MobileFieldApp />;
  }

  const persistSession = useCallback((nextUser: UserProfile, token: string) => {
    apiClient.setToken(token);
    setUser(nextUser);
    try {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
      sessionStorage.setItem(USER_STORAGE_KEY, JSON.stringify(nextUser));
    } catch {
      // ignore storage errors
    }
  }, []);

  const handleLogin = useCallback(
    async (username: string, password: string) => {
      const res = await apiClient.login(username, password);
      persistSession(res.user, res.access_token);
    },
    [persistSession]
  );

  const handleLogout = useCallback(() => {
    apiClient.setToken(null);
    setUser(null);
    setActiveIncidentId(null);
    setActiveIncidentLabel(null);
    try {
      sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      sessionStorage.removeItem(USER_STORAGE_KEY);
    } catch {
      // ignore
    }
    navigate("landing");
  }, [navigate]);

  const handleActiveIncident = useCallback((id: string | null, label?: string | null) => {
    setActiveIncidentId(id);
    if (label !== undefined) {
      setActiveIncidentLabel(label);
    }
  }, []);

  if (view === "landing") {
    return (
      <LandingPage
        user={user}
        activeIncidentLabel={activeIncidentLabel}
        onNavigate={navigate}
        onLogout={user ? handleLogout : undefined}
      />
    );
  }

  if (view === "voice") {
    return (
      <VoiceAgentPage
        user={user}
        activeIncidentId={activeIncidentId}
        activeIncidentLabel={activeIncidentLabel}
        onSessionEstablished={persistSession}
        onIncidentCreated={(id, label) => handleActiveIncident(id, label)}
        onNavigate={navigate}
        onLogout={user ? handleLogout : undefined}
      />
    );
  }

  if (!user) {
    return (
      <div className="login-page-frame">
        <TopBarNav
          activeView="console"
          user={null}
          activeIncidentLabel={activeIncidentLabel}
          variant="floating"
          onNavigate={navigate}
        />
        <LoginPanel onLogin={handleLogin} onQuickVoice={() => navigate("voice")} />
      </div>
    );
  }

  return (
    <DashboardPage
      user={user}
      initialIncidentId={activeIncidentId}
      onActiveIncidentChange={(id, label) => handleActiveIncident(id, label)}
      onNavigate={navigate}
      onLogout={handleLogout}
    />
  );
}

export default App;

import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { LoginPanel } from "./components/LoginPanel";
import { TopBarNav, type AppView } from "./components/TopBarNav";
import { VoiceDock } from "./components/VoiceDock";
import { useOperationalSocket } from "./hooks/useOperationalSocket";
import type { DrawerTab } from "./pages/DashboardPage";
import { usePipeline } from "./team/usePipeline";
import { apiClient, isMobileAppMode } from "./services/api";
import type { AssistantReply, UserProfile } from "./types/contracts";
import { INTERNET_ACCURACY_M, UNKNOWN_PLACE, useVoiceAssistant, type VoicePosition } from "./voice/useVoiceAssistant";

const LandingPage = lazy(() =>
  import("./pages/LandingPage").then((m) => ({ default: m.LandingPage }))
);
const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage }))
);
const MobileFieldApp = lazy(() =>
  import("./pages/MobileFieldApp").then((m) => ({ default: m.MobileFieldApp }))
);
const TeamPage = lazy(() =>
  import("./pages/TeamPage").then((m) => ({ default: m.TeamPage }))
);
const VoiceAgentPage = lazy(() =>
  import("./pages/VoiceAgentPage").then((m) => ({ default: m.VoiceAgentPage }))
);

const TOKEN_STORAGE_KEY = "pralaya_auth_token_v1";
const USER_STORAGE_KEY = "pralaya_auth_user_v1";

const VIEW_BY_COMMAND: Record<"overview" | "voice" | "map" | "team", AppView> = {
  overview: "landing",
  voice: "voice",
  map: "console",
  team: "team",
};

function parseHashView(): AppView {
  if (typeof window === "undefined") return "landing";
  const raw = window.location.hash.replace(/^#\/?/, "").trim().toLowerCase();
  if (raw === "voice" || raw.startsWith("voice/")) return "voice";
  if (raw === "team") return "team";
  if (raw === "command-centre" || raw === "console" || raw.startsWith("command")) {
    return "console";
  }
  return "landing";
}

function viewToHash(view: AppView): string {
  if (view === "voice") return "#/voice";
  if (view === "team") return "#/team";
  if (view === "console") return "#/command-centre";
  return "#/";
}

function readStoredSession(): { user: UserProfile | null; token: string | null } {
  try {
    const token = sessionStorage.getItem(TOKEN_STORAGE_KEY);
    const rawUser = sessionStorage.getItem(USER_STORAGE_KEY);
    if (token && rawUser) {
      const user = JSON.parse(rawUser) as UserProfile;
      apiClient.setToken(token, "web");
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
  const viewRef = useRef<AppView>(view);
  viewRef.current = view;
  const [user, setUser] = useState<UserProfile | null>(initialSession.user);
  const [activeIncidentId, setActiveIncidentId] = useState<string | null>(null);
  const [signedOut, setSignedOut] = useState(false);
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
      const nextMobile = isMobileAppMode();
      setMobileMode(nextMobile);
      setView(parseHashView());
      if (!nextMobile) {
        const stored = readStoredSession();
        if (stored.token) {
          apiClient.setToken(stored.token, "web");
        }
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const persistSession = useCallback((nextUser: UserProfile, token: string) => {
    apiClient.setToken(token, "web");
    setUser(nextUser);
    setSignedOut(false);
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
    apiClient.setToken(null, "web");
    setUser(null);
    setSignedOut(true);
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

  // --- Hands-free voice: one assistant serves every web page ---
  const [requestedTab, setRequestedTab] = useState<{ tab: DrawerTab } | null>(null);
  const positionRef = useRef<VoicePosition>({
    latitude: null,
    longitude: null,
    label: UNKNOWN_PLACE,
  });

  useEffect(() => {
    if (mobileMode) return;
    const locate = () =>
      apiClient
        .getPublicTelemetry()
        .then(({ sector }) => {
          if (sector.source !== "live-geoip" || positionRef.current.latitude !== null) return;
          positionRef.current = {
            latitude: sector.latitude,
            longitude: sector.longitude,
            label: sector.label,
            accuracy: INTERNET_ACCURACY_M,
          };
        })
        .catch(() => {});
    if (!navigator.geolocation) {
      void locate();
      return;
    }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        positionRef.current = {
          latitude: coords.latitude,
          longitude: coords.longitude,
          label: UNKNOWN_PLACE, // The server looks up the real address
          accuracy: coords.accuracy,
        };
      },
      () => void locate(),
      { timeout: 10000 }
    );
  }, [mobileMode]);

  const loginInFlightRef = useRef<Promise<void> | null>(null);
  const ensureSession = useCallback(
    async (renew: boolean) => {
      if (!renew && apiClient.getToken("web")) return;
      if (!loginInFlightRef.current) {
        // Hands-free HQ console signs in with the demo account (ENABLE_DEMO_USERS on the server).
        loginInFlightRef.current = apiClient
          .login("collector.ntr", "PralayaDev!2026")
          .then((res) => {
            persistSession(res.user, res.access_token);
          })
          .finally(() => {
            loginInFlightRef.current = null;
          });
      }
      await loginInFlightRef.current;
    },
    [persistSession]
  );

  const handleVoiceReply = useCallback(
    (reply: AssistantReply) => {
      if (reply.incident_id) handleActiveIncident(reply.incident_id, reply.incident_location);
      if (reply.ui_tab) setRequestedTab({ tab: reply.ui_tab });
      // A new report was just watched live on the team page; stay there for the result.
      if (reply.report_recorded) navigate("team");
      else if (reply.ui_view) navigate(VIEW_BY_COMMAND[reply.ui_view]);
    },
    [handleActiveIncident, navigate]
  );

  const assistant = useVoiceAssistant({
    enabled: !mobileMode && !signedOut,
    greeting: "PRALAYA X is ready. Clap twice, or snap your fingers twice, to wake me.",
    startAsleep: view !== "voice",
    sleepAfterMs: 5 * 60 * 1000,
    onWake: () => {
      if (viewRef.current === "landing") navigate("team");
    },
    activeIncidentId,
    getPosition: () => positionRef.current,
    ensureSession,
    onReply: handleVoiceReply,
  });

  // Opening the voice page wakes the assistant once; after that it may fall asleep there too.
  const wokenByPageRef = useRef(false);
  useEffect(() => {
    if (mobileMode || view !== "voice") {
      wokenByPageRef.current = false;
    } else if (assistant.phase === "listening") {
      wokenByPageRef.current = true;
    } else if (
      assistant.phase === "needs-touch" ||
      (assistant.phase === "paused" && !wokenByPageRef.current)
    ) {
      wokenByPageRef.current = true;
      assistant.wake();
    }
  }, [mobileMode, view, assistant.phase, assistant.wake]);

  // Field reports are analysed on the server; tell HQ aloud when one is ready to decide.
  const fieldReportsRef = useRef(new Map<string, string>());
  const { pipeline, onEvent: onPipelineEvent, load: loadPipeline } = usePipeline();
  const refreshPipeline = useCallback(
    (id: string) => apiClient.getIncidentDetail(id).then(loadPipeline).catch(() => {}),
    [loadPipeline]
  );
  useEffect(() => {
    if (activeIncidentId && user) void refreshPipeline(activeIncidentId);
  }, [activeIncidentId, refreshPipeline, user]);

  const live = useOperationalSocket(Boolean(user) && !mobileMode, (event, payload) => {
    onPipelineEvent(event, payload);
    // Someone just described a hazard here: bring the team on stage while they work.
    if (event === "pipeline_started" && assistant.phase === "thinking") navigate("team");
    if (
      (event === "incident_analyzed" || event === "approval_decided") &&
      payload.incident_id === pipeline.incidentId
    ) {
      void refreshPipeline(String(payload.incident_id));
    }
    const id = String(payload.incident_id ?? "");
    if (event === "field_report_received") {
      fieldReportsRef.current.set(id, String(payload.reported_location ?? "the field"));
    } else if (event === "incident_analyzed" && fieldReportsRef.current.has(id)) {
      const place = fieldReportsRef.current.get(id)!.split(",").slice(0, 2).join(",");
      fieldReportsRef.current.delete(id);
      assistant.announce(
        `New field report from ${place} is analysed. Say latest incident to hear it.`,
        "en-IN"
      );
    }
  });

  if (mobileMode) {
    return (
      <Suspense fallback={null}>
        <MobileFieldApp />
      </Suspense>
    );
  }

  if (view === "landing") {
    return (
      <Suspense fallback={null}>
        <LandingPage
          user={user}
          activeIncidentLabel={activeIncidentLabel}
          onNavigate={navigate}
          onLogout={user ? handleLogout : undefined}
        />
        <VoiceDock assistant={assistant} />
      </Suspense>
    );
  }

  if (view === "voice") {
    return (
      <Suspense fallback={null}>
        <VoiceAgentPage
          user={user}
          assistant={assistant}
          activeIncidentId={activeIncidentId}
          activeIncidentLabel={activeIncidentLabel}
          onNavigate={navigate}
          onLogout={user ? handleLogout : undefined}
        />
      </Suspense>
    );
  }

  if (view === "team") {
    return (
      <Suspense fallback={null}>
        <TeamPage
          user={user}
          assistant={assistant}
          pipeline={pipeline}
          live={live}
          activeIncidentLabel={activeIncidentLabel}
          onNavigate={navigate}
          onLogout={user ? handleLogout : undefined}
        />
      </Suspense>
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
        <VoiceDock assistant={assistant} />
      </div>
    );
  }

  return (
    <Suspense fallback={null}>
      <DashboardPage
        user={user}
        assistant={assistant}
        requestedTab={requestedTab}
        initialIncidentId={activeIncidentId}
        onActiveIncidentChange={handleActiveIncident}
        onNavigate={navigate}
        onLogout={handleLogout}
      />
    </Suspense>
  );
}

export default App;

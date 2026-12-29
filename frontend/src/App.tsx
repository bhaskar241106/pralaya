import { useState } from "react";
import { LoginPanel } from "./components/LoginPanel";
import { DashboardPage } from "./pages/DashboardPage";
import { LandingPage } from "./pages/LandingPage";
import { VoiceAgentPage } from "./pages/VoiceAgentPage";
import { apiClient } from "./services/api";
import type { UserProfile } from "./types/contracts";

type AppView = "landing" | "voice" | "console";

export function App() {
  const [view, setView] = useState<AppView>("landing");
  const [user, setUser] = useState<UserProfile | null>(null);

  async function handleLogin(username: string, password: string) {
    const res = await apiClient.login(username, password);
    apiClient.setToken(res.access_token);
    setUser(res.user);
  }

  function handleLogout() {
    apiClient.setToken(null);
    setUser(null);
    setView("landing");
  }

  if (view === "landing") {
    return (
      <LandingPage
        onOpenVoiceAgent={() => setView("voice")}
        onOpenCommandConsole={() => setView("console")}
      />
    );
  }

  if (view === "voice") {
    return (
      <VoiceAgentPage
        onBackToGlobe={() => setView("landing")}
        onOpenCommandMap={() => setView("console")}
      />
    );
  }

  if (!user) {
    return <LoginPanel onLogin={handleLogin} />;
  }

  return <DashboardPage user={user} onLogout={handleLogout} />;
}

export default App;

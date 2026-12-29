import { useState } from "react";
import { LoginPanel } from "./components/LoginPanel";
import { DashboardPage } from "./pages/DashboardPage";
import { apiClient } from "./services/api";
import type { UserProfile } from "./types/contracts";

export function App() {
  const [user, setUser] = useState<UserProfile | null>(null);

  async function handleLogin(username: string, password: string) {
    const res = await apiClient.login(username, password);
    apiClient.setToken(res.access_token);
    setUser(res.user);
  }

  function handleLogout() {
    apiClient.setToken(null);
    setUser(null);
  }

  if (!user) {
    return <LoginPanel onLogin={handleLogin} />;
  }

  return <DashboardPage user={user} onLogout={handleLogout} />;
}

export default App;

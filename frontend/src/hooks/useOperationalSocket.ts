import { useEffect, useState } from "react";
import { apiClient } from "../services/api";

export function useOperationalSocket(enabled: boolean, onEvent: () => void) {
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!enabled) return;

    const ws = new WebSocket(apiClient.getWebSocketUrl());

    ws.onopen = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data) as { event?: string };
        if (msg.event === "incident_analyzed" || msg.event === "approval_decided") {
          onEvent();
        }
      } catch {
        // ignore non-json frames
      }
    };

    return () => {
      ws.close();
    };
  }, [enabled, onEvent]);

  return connected;
}

import { useEffect, useState } from "react";

export function useOperationalSocket(enabled: boolean, onEvent: () => void) {
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!enabled) return;

    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${protocol}://${window.location.host}/ws/incidents`;
    const ws = new WebSocket(wsUrl);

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

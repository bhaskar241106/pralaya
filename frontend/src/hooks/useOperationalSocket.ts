import { useEffect, useState } from "react";
import { apiClient } from "../services/api";
import type { AgentTraceStep } from "../types/contracts";

export function useOperationalSocket(
  enabled: boolean,
  onEvent: () => void,
  onTrace?: (step: AgentTraceStep) => void
) {
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!enabled) return;

    const ws = new WebSocket(apiClient.getWebSocketUrl());

    ws.onopen = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data) as {
          event?: string;
          payload?: AgentTraceStep;
        };
        if (msg.event === "agent_trace" && msg.payload && onTrace) {
          onTrace(msg.payload);
        } else if (
          msg.event === "incident_analyzed" ||
          msg.event === "approval_decided" ||
          msg.event === "field_report_received"
        ) {
          onEvent();
        }
      } catch {
        // ignore non-json frames
      }
    };

    return () => {
      ws.close();
    };
  }, [enabled, onEvent, onTrace]);

  return connected;
}

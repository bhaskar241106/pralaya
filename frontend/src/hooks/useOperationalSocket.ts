import { useEffect, useRef, useState } from "react";
import { apiClient } from "../services/api";
import type { AgentTraceStep } from "../types/contracts";

export function useOperationalSocket(
  enabled: boolean,
  onEvent: () => void,
  onTrace?: (step: AgentTraceStep) => void
) {
  const [connected, setConnected] = useState(false);
  const onEventRef = useRef(onEvent);
  const onTraceRef = useRef(onTrace);
  onEventRef.current = onEvent;
  onTraceRef.current = onTrace;

  useEffect(() => {
    if (!enabled) return;

    let disposed = false;
    let ws: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (disposed) return;
      try {
        ws = new WebSocket(apiClient.getWebSocketUrl());
      } catch {
        setConnected(false);
        return;
      }

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (!disposed) {
          retryTimer = setTimeout(connect, 4000);
        }
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as {
            event?: string;
            payload?: AgentTraceStep;
          };
          if (msg.event === "agent_trace" && msg.payload && onTraceRef.current) {
            onTraceRef.current(msg.payload);
          } else if (
            msg.event === "incident_analyzed" ||
            msg.event === "approval_decided" ||
            msg.event === "field_report_received"
          ) {
            onEventRef.current();
          }
        } catch {
          // ignore non-json frames
        }
      };
    };

    connect();

    return () => {
      disposed = true;
      if (retryTimer) clearTimeout(retryTimer);
      ws?.close();
    };
  }, [enabled]);

  return connected;
}

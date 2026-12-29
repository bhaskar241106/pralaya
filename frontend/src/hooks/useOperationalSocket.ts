import { useEffect, useRef, useState } from "react";
import { apiClient } from "../services/api";
import type { AgentTraceStep } from "../types/contracts";

export function useOperationalSocket(
  enabled: boolean,
  onEvent: (event: string, payload: Record<string, unknown>) => void,
  onTrace?: (step: AgentTraceStep) => void
) {
  const [connected, setConnected] = useState(false);
  const [token, setToken] = useState<string | null>(() => apiClient.getToken());
  const onEventRef = useRef(onEvent);
  const onTraceRef = useRef(onTrace);
  onEventRef.current = onEvent;
  onTraceRef.current = onTrace;

  useEffect(() => {
    setToken(apiClient.getToken());
    return apiClient.subscribeTokenChange(() => {
      setToken(apiClient.getToken());
    });
  }, [enabled]);

  useEffect(() => {
    if (!enabled || !token) {
      setConnected(false);
      return;
    }

    let disposed = false;
    let ws: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (disposed || !apiClient.getToken()) return;
      try {
        ws = new WebSocket(apiClient.getWebSocketUrl());
      } catch {
        setConnected(false);
        return;
      }

      ws.onopen = () => {
        if (disposed) {
          ws?.close();
          return;
        }
        setConnected(true);
      };
      ws.onclose = (ev) => {
        setConnected(false);
        if (!disposed && ev.code !== 4401 && Boolean(apiClient.getToken())) {
          retryTimer = setTimeout(connect, 4000);
        }
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as {
            event?: string;
            payload?: unknown;
          };
          if (msg.event === "agent_trace" && msg.payload && onTraceRef.current) {
            onTraceRef.current(msg.payload as AgentTraceStep);
          } else if (
            msg.event === "pipeline_started" ||
            msg.event === "pipeline_failed" ||
            msg.event === "agent_status" ||
            msg.event === "agent_activity" ||
            msg.event === "incident_analyzed" ||
            msg.event === "approval_decided" ||
            msg.event === "field_report_received"
          ) {
            onEventRef.current(msg.event, (msg.payload ?? {}) as Record<string, unknown>);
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
  }, [enabled, token]);

  return connected;
}

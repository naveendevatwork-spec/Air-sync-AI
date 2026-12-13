import { useEffect, useRef, useState } from 'react';

export interface RealtimeMessage {
  event: string;
  payload: Record<string, unknown>;
}

const WS_BASE = import.meta.env.VITE_WS_BASE_URL || 'ws://localhost:8000/ws';

export function useRealtimeUpdates(
  role: string | undefined,
  userId: string | undefined,
  airlineId: string | null | undefined,
  onEvent: (msg: RealtimeMessage) => void
) {
  const [connected, setConnected] = useState(false);
  const [lastAlert, setLastAlert] = useState<string | null>(null);
  const cbRef = useRef(onEvent);
  cbRef.current = onEvent;

  useEffect(() => {
    if (!role || !userId) return;
    let closed = false;
    let ws: WebSocket | null = null;
    let retryTimer: number | undefined;

    const connect = () => {
      const params = new URLSearchParams({ role, user_id: userId });
      if (airlineId) params.set('airline_id', airlineId);
      const url = `${WS_BASE}/updates?${params.toString()}`;
      ws = new WebSocket(url);

      ws.onopen = () => {
        setConnected(true);
      };

      ws.onmessage = (evt) => {
        try {
          const parsed = JSON.parse(evt.data) as RealtimeMessage;
          if (parsed.event === 'pong') {
            return;
          }
          if (parsed.event === 'passenger_notification' && parsed.payload?.message) {
            setLastAlert(String(parsed.payload.message));
          } else if (parsed.event === 'flight_update' && parsed.payload?.flight_number) {
            setLastAlert(
              `Live Update: Flight ${parsed.payload.flight_number} is now ${parsed.payload.status}` +
                (parsed.payload.delay_minutes ? ` (+${parsed.payload.delay_minutes}m)` : '')
            );
          }
          cbRef.current(parsed);
        } catch {
          // ignore non-JSON
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!closed) {
          retryTimer = window.setTimeout(connect, 3000);
        }
      };
    };

    connect();
    const pingTimer = window.setInterval(() => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send('ping');
      }
    }, 20000);

    return () => {
      closed = true;
      window.clearInterval(pingTimer);
      if (retryTimer) window.clearTimeout(retryTimer);
      if (ws) ws.close();
    };
  }, [role, userId, airlineId]);

  return { connected, lastAlert, dismissAlert: () => setLastAlert(null) };
}

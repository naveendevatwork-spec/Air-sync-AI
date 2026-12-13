import React, { useEffect, useState } from 'react';
import { Activity, Bell, Database, RefreshCw, Server } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { NotificationItem } from '../../types';

export const OpsMonitoringPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [summary, setSummary] = useState<{ metrics: any; health: any } | null>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [legacyDemo, setLegacyDemo] = useState<{
    airline_code: string;
    lookup: Record<string, unknown>;
    health: Record<string, unknown>;
    sample_soap_request_xml: string;
  } | null>(null);

  const load = async () => {
    const [sum, leg, notes] = await Promise.all([
      api.monitoringSummary(),
      api.opsLegacyDemo(),
      api.opsNotifications(),
    ]);
    setSummary(sum);
    setLegacyDemo(leg);
    setNotifications(notes);
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  if (!summary) return <div className="card">Loading real-time system observability & notifications...</div>;

  const { metrics, health } = summary;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Activity size={20} color="var(--navy-900)" />
            <div>
              <h2 style={{ margin: 0, fontSize: '20px' }}>
                Notifications & Operations Observability
              </h2>
              <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                Uptime: {metrics.uptime_seconds}s • Scrape endpoint: <code>/metrics</code>
              </div>
            </div>
          </div>
          <button className="btn btn-outline" onClick={() => void load()}>
            <RefreshCw size={15} /> Refresh
          </button>
        </div>
      </div>

      <div className="grid grid-4">
        <div className="card">
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>API LATENCY & ERRORS</div>
          <div style={{ fontSize: '24px', fontWeight: 700, marginTop: '6px' }}>
            {metrics.api.avg_latency_ms} ms
          </div>
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
            p95: {metrics.api.p95_latency_ms} ms • {metrics.api.total_requests} reqs (
            {metrics.api.error_rate_percent}% err)
          </div>
        </div>

        <div className="card">
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>CACHE PERFORMANCE</div>
          <div style={{ fontSize: '24px', fontWeight: 700, marginTop: '6px' }}>
            {metrics.cache.hit_rate_percent}% Hit Rate
          </div>
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
            {metrics.cache.hits} hits / {metrics.cache.misses} misses ({health.databases.redis.mode})
          </div>
        </div>

        <div className="card">
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>EVENT STREAMING</div>
          <div style={{ fontSize: '24px', fontWeight: 700, marginTop: '6px' }}>
            {metrics.events.consumed}/{metrics.events.published}
          </div>
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
            Backlog: {metrics.events.backlog} • Mode: {health.streaming.mode}
          </div>
        </div>

        <div className="card">
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>AI AGENT & LEGACY SOAP</div>
          <div style={{ fontSize: '24px', fontWeight: 700, marginTop: '6px' }}>
            {metrics.agent.tool_calls} Tools
          </div>
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
            SOAP Calls: {metrics.legacy_soap.calls} ({metrics.legacy_soap.avg_latency_ms} ms avg)
          </div>
        </div>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
          <Bell size={18} color="var(--amber-600)" />
          <h3 style={{ margin: 0, fontSize: '16px' }}>Airline-Scoped Notification Dispatch Log ({notifications.length})</h3>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Audience</th>
                <th>Type</th>
                <th>Title</th>
                <th>Message</th>
                <th>Timestamp</th>
              </tr>
            </thead>
            <tbody>
              {notifications.slice(0, 12).map((n) => (
                <tr key={n.id}>
                  <td><span className="badge badge-sky">{n.audience}</span></td>
                  <td><StatusBadge status={n.notification_type} /></td>
                  <td><strong>{n.title}</strong></td>
                  <td style={{ fontSize: '13px' }}>{n.message}</td>
                  <td style={{ fontSize: '12px' }}>{formatDateTime(n.created_at)}</td>
                </tr>
              ))}
              {notifications.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ textAlign: 'center', color: 'var(--slate-500)', padding: '16px' }}>
                    No notifications emitted yet for this airline.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <Database size={18} color="var(--sky-600)" />
            <h3 style={{ margin: 0, fontSize: '16px' }}>Connected Datastores & Services</h3>
          </div>
          <ul style={{ margin: 0, paddingLeft: '18px', display: 'grid', gap: '8px', fontSize: '14px' }}>
            <li>
              <strong>Relational DB:</strong> <code>{health.databases.relational.mode}</code> (
              {health.databases.relational.connected ? 'connected' : 'offline'})
            </li>
            <li>
              <strong>Baggage NoSQL:</strong> <code>{health.databases.mongodb.mode}</code> (
              {health.databases.mongodb.connected ? 'connected' : 'offline'})
            </li>
            <li>
              <strong>Cache:</strong> <code>{health.databases.redis.mode}</code>
            </li>
            <li>
              <strong>Streaming Bus:</strong> <code>{health.streaming.mode}</code> (Worker alive:{' '}
              {String(health.streaming.worker_alive)})
            </li>
            <li>
              <strong>Legacy SOAP:</strong> <code>{health.legacy_soap.mode}</code>
            </li>
            {health.oag_flight_data && (
              <li>
                <strong>OAG Flight Data:</strong>{' '}
                <code>
                  {health.oag_flight_data.enabled ? 'enabled' : 'disabled'}
                </code>{' '}
                • {health.oag_flight_data.total_api_calls} calls / {health.oag_flight_data.cache_hits}{' '}
                cache hits
              </li>
            )}
            <li>
              <strong>AI Agent Provider:</strong> <code>{health.llm_agent.provider}</code> /{' '}
              <code>{health.llm_agent.model}</code> ({health.llm_agent.mode})
            </li>
          </ul>
        </div>

        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <Server size={18} color="var(--sky-600)" />
            <h3 style={{ margin: 0, fontSize: '16px' }}>Legacy SOAP/XML Adapter Payload</h3>
          </div>
          {legacyDemo && (
            <pre
              className="mono"
              style={{
                background: 'var(--navy-950)',
                color: '#e2e8f0',
                padding: '12px',
                borderRadius: '10px',
                fontSize: '11px',
                overflowX: 'auto',
                margin: 0,
              }}
            >
              {legacyDemo.sample_soap_request_xml}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
};

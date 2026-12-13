import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, Bell, Building2, CheckCircle, Zap } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { Flight, NotificationItem, OpsOverview } from '../../types';

export const OpsOverviewPage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const [overview, setOverview] = useState<OpsOverview | null>(null);
  const [firstFlight, setFirstFlight] = useState<Flight | null>(null);
  const [alerts, setAlerts] = useState<NotificationItem[]>([]);
  const [events, setEvents] = useState<
    Array<{
      event_id: string;
      topic: string;
      event_type: string;
      timestamp: string;
      status?: string;
      retries?: number;
    }>
  >([]);
  const [streamMode, setStreamMode] = useState('local_async_bus_fallback');
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const [ov, flights, ev, notifs] = await Promise.all([
      api.opsOverview(),
      api.opsFlights(),
      api.monitoringEvents(),
      api.opsNotifications(),
    ]);
    setOverview(ov);
    setFirstFlight(flights[0] ?? null);
    setEvents(ev.events);
    setStreamMode(ev.mode);
    setAlerts(notifs.slice(0, 6));
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  const triggerSampleDelay = async () => {
    if (!firstFlight) return;
    setBusy(true);
    try {
      await api.opsDisruptFlight(firstFlight.flight_number, {
        status: 'DELAYED',
        delay_minutes: 180,
        disruption_reason: `Late inbound aircraft & weather hold (${overview?.airline_name || 'Ops'})`,
        trigger_recovery: true,
      });
      await load();
      onMutated();
    } finally {
      setBusy(false);
    }
  };

  const restoreSampleFlight = async () => {
    if (!firstFlight) return;
    setBusy(true);
    try {
      await api.opsDisruptFlight(firstFlight.flight_number, {
        status: 'ON_TIME',
        delay_minutes: 0,
        trigger_recovery: false,
      });
      await load();
      onMutated();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="card-navy">
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '14px',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
              <Building2 size={16} />
              <span style={{ fontSize: '12px', fontWeight: 700, letterSpacing: '0.06em', opacity: 0.9 }}>
                {overview ? `${overview.airline_name.toUpperCase()} (${overview.airline_code}) TENANT` : 'AIRLINE TENANT'}
              </span>
            </div>
            <h2 style={{ margin: '0 0 4px', fontSize: '22px' }}>
              {overview ? `${overview.airline_name} Operations Control` : 'Operations Control Overview'}
            </h2>
            <div style={{ fontSize: '13px', opacity: 0.82 }}>
              Strict airline-isolated operational telemetry across Supabase PostgreSQL, MongoDB Atlas & Kafka
            </div>
          </div>

          {firstFlight && (
            <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
              <button className="btn btn-amber" disabled={busy} onClick={triggerSampleDelay}>
                <AlertTriangle size={15} />
                Trigger {firstFlight.flight_number} 180m Delay
              </button>
              <button className="btn btn-outline" disabled={busy} onClick={restoreSampleFlight}>
                <CheckCircle size={15} />
                Restore {firstFlight.flight_number} On-Time
              </button>
            </div>
          )}
        </div>
      </div>

      {overview && (
        <div className="grid grid-4">
          <div className="card">
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>UPCOMING / TODAY FLIGHTS</div>
            <div style={{ fontSize: '26px', fontWeight: 700, marginTop: '4px' }}>
              {overview.total_upcoming_flights} / {overview.flights_operating_today}
            </div>
            <div style={{ fontSize: '12px', color: 'var(--green-600)' }}>
              {overview.on_time_flights} On-Time
            </div>
          </div>
          <div className="card">
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>DELAYED / CANCELLED</div>
            <div style={{ fontSize: '26px', fontWeight: 700, marginTop: '4px', color: 'var(--amber-600)' }}>
              {overview.delayed_flights} / {overview.cancelled_flights}
            </div>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              Operational Alerts: {overview.operational_alerts}
            </div>
          </div>
          <div className="card">
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>PASSENGERS BOOKED / AFFECTED</div>
            <div style={{ fontSize: '26px', fontWeight: 700, marginTop: '4px', color: 'var(--red-600)' }}>
              {overview.passengers_booked} / {overview.affected_passengers}
            </div>
            <div style={{ fontSize: '12px', color: 'var(--sky-600)' }}>
              {overview.successful_rebookings} Rebooked • {overview.pending_rebooking_requests} Pending Offers
            </div>
          </div>
          <div className="card">
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>BAGGAGE TRANSIT & VOUCHERS</div>
            <div style={{ fontSize: '26px', fontWeight: 700, marginTop: '4px', color: 'var(--navy-900)' }}>
              {overview.baggage_in_transit} Bags / {overview.vouchers_issued} Vch
            </div>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              {overview.baggage_transfers} transfers • {overview.baggage_exceptions} exceptions •{' '}
              {overview.vouchers_redeemed} redeemed
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-2">
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <Bell size={18} color="var(--amber-600)" />
            <h3 style={{ margin: 0, fontSize: '17px' }}>Recent Operational Alerts</h3>
          </div>
          {alerts.length === 0 ? (
            <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>
              No operational alerts logged for this airline yet.
            </div>
          ) : (
            <div style={{ display: 'grid', gap: '10px' }}>
              {alerts.map((a) => (
                <div
                  key={a.id}
                  style={{
                    padding: '10px 12px',
                    borderRadius: '10px',
                    border: '1px solid var(--slate-200)',
                    background: 'var(--slate-50)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px' }}>
                    <strong style={{ fontSize: '13px' }}>{a.title}</strong>
                    <StatusBadge status={a.notification_type} />
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--slate-700)', marginTop: '4px' }}>
                    {a.message}
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--slate-500)', marginTop: '4px' }}>
                    {formatDateTime(a.created_at)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              marginBottom: '14px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Zap size={18} color="var(--sky-600)" />
              <h3 style={{ margin: 0, fontSize: '17px' }}>Event Bus Processing Log</h3>
            </div>
            <span className="badge badge-sky">
              <Activity size={13} />
              Mode: {streamMode}
            </span>
          </div>

          {events.length === 0 ? (
            <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>
              Trigger a delay, booking, or baggage scan to observe real-time event processing.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Topic</th>
                    <th>Event</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {events.slice(0, 8).map((ev) => (
                    <tr key={ev.event_id}>
                      <td className="mono" style={{ fontSize: '12px' }}>
                        {ev.topic}
                      </td>
                      <td>
                        <StatusBadge status={ev.event_type} />
                      </td>
                      <td style={{ fontSize: '12px' }}>{formatDateTime(ev.timestamp)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

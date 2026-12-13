import React, { useEffect, useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { DisruptionEventItem, Flight } from '../../types';

export const OpsDisruptionsPage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const [flights, setFlights] = useState<Flight[]>([]);
  const [events, setEvents] = useState<DisruptionEventItem[]>([]);
  const [selectedFlight, setSelectedFlight] = useState('');
  const [status, setStatus] = useState<'DELAYED' | 'CANCELLED' | 'ON_TIME'>('DELAYED');
  const [delayMinutes, setDelayMinutes] = useState(180);
  const [reason, setReason] = useState('Weather & ATC congestion hold');
  const [triggerRecovery, setTriggerRecovery] = useState(true);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const [fl, ev] = await Promise.all([api.opsFlights(), api.opsDisruptions()]);
      setFlights(fl);
      setEvents(ev);
      if (fl.length > 0 && !selectedFlight) {
        setSelectedFlight(fl[0].flight_number);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load disruption control data.');
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFlight) return;
    setBusy(true);
    setFeedback(null);
    setError(null);
    try {
      await api.opsDisruptFlight(selectedFlight, {
        status,
        delay_minutes: status === 'DELAYED' ? Number(delayMinutes) : 0,
        disruption_reason: reason,
        trigger_recovery: status === 'ON_TIME' ? false : triggerRecovery,
      });
      setFeedback(
        `Applied ${status} to ${selectedFlight}. Affected passenger bookings & smart recovery offers updated.`
      );
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to apply disruption.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '14px' }}>
          <AlertTriangle size={20} color="var(--amber-600)" />
          <div>
            <h2 style={{ margin: 0, fontSize: '20px' }}>Flight Disruption & Recovery Trigger</h2>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              Delay or cancel flights, generate FASTEST / BALANCED / FLEXIBLE passenger offers, and emit real-time notifications
            </div>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="grid grid-4">
          <div>
            <label className="label">Airline Flight</label>
            <select
              className="select"
              value={selectedFlight}
              onChange={(e) => setSelectedFlight(e.target.value)}
            >
              {flights.map((f) => (
                <option key={f.id} value={f.flight_number}>
                  {f.flight_number} ({f.origin_code} → {f.destination_code}) • {f.status}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Action / Status</label>
            <select
              className="select"
              value={status}
              onChange={(e) => setStatus(e.target.value as 'DELAYED' | 'CANCELLED' | 'ON_TIME')}
            >
              <option value="DELAYED">Mark Delayed</option>
              <option value="CANCELLED">Mark Cancelled</option>
              <option value="ON_TIME">Restore On-Time</option>
            </select>
          </div>
          <div>
            <label className="label">Delay Duration (Minutes)</label>
            <input
              className="input"
              type="number"
              min={0}
              max={1440}
              disabled={status !== 'DELAYED'}
              value={delayMinutes}
              onChange={(e) => setDelayMinutes(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Auto-Generate Recovery Offers</label>
            <select
              className="select"
              value={triggerRecovery ? 'yes' : 'no'}
              onChange={(e) => setTriggerRecovery(e.target.value === 'yes')}
            >
              <option value="yes">Yes — Trigger Smart Recovery</option>
              <option value="no">No — Alert Only</option>
            </select>
          </div>
          <div style={{ gridColumn: '1 / -1' }}>
            <label className="label">Disruption Reason</label>
            <input
              className="input"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
            />
          </div>
          <div style={{ gridColumn: '1 / -1' }}>
            <button className="btn btn-amber" type="submit" disabled={busy || !selectedFlight}>
              {busy ? 'Applying Disruption Workflow...' : 'Publish Disruption & Notify Affected Passengers'}
            </button>
          </div>
        </form>

        {feedback && <div className="alert-banner alert-sky" style={{ marginTop: '12px', marginBottom: 0 }}>{feedback}</div>}
        {error && <div className="alert-banner alert-red" style={{ marginTop: '12px', marginBottom: 0 }}>{error}</div>}
      </div>

      <div className="card">
        <h3 style={{ margin: '0 0 14px', fontSize: '17px' }}>Airline Disruption History</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Flight</th>
                <th>Event Type</th>
                <th>Delay</th>
                <th>Reason</th>
                <th>Affected PNRs</th>
                <th>Recovery Workflow</th>
                <th>Logged At</th>
              </tr>
            </thead>
            <tbody>
              {events.map((ev) => (
                <tr key={ev.id}>
                  <td><strong>{ev.flight_number || ev.flight_id}</strong></td>
                  <td><StatusBadge status={ev.event_type} /></td>
                  <td>{ev.delay_minutes > 0 ? `+${ev.delay_minutes}m` : '—'}</td>
                  <td>{ev.reason}</td>
                  <td>{ev.affected_bookings_count}</td>
                  <td>{ev.recovery_triggered ? 'Offers Generated' : 'Alert Only'}</td>
                  <td style={{ fontSize: '12px' }}>{formatDateTime(ev.created_at)}</td>
                </tr>
              ))}
              {events.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ textAlign: 'center', color: 'var(--slate-500)', padding: '20px' }}>
                    No disruptions recorded for this airline yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

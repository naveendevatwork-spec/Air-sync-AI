import React, { useEffect, useState } from 'react';
import { Eye, PlaneTakeoff, Plus, Search, X } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime, formatTime } from '../../utils/format';
import type { BaggageRecord, Flight } from '../../types';

export const OpsFlightsPage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const [flights, setFlights] = useState<Flight[]>([]);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [gateDraft, setGateDraft] = useState<Record<string, string>>({});
  const [terminalDraft, setTerminalDraft] = useState<Record<string, string>>({});
  const [boardingDraft, setBoardingDraft] = useState<Record<string, string>>({});
  const [showCreate, setShowCreate] = useState(false);
  const [newFlight, setNewFlight] = useState({
    flight_number: '',
    origin_code: 'TRV',
    destination_code: 'DEL',
    scheduled_departure: new Date(Date.now() + 5 * 3600 * 1000).toISOString().slice(0, 16),
    scheduled_arrival: new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 16),
    terminal: 'T1',
    gate: 'B6',
    aircraft_type: 'Airbus A321neo',
    base_fare: 170,
    seat_count: 12,
  });
  const [selectedDetails, setSelectedDetails] = useState<{
    flight: Flight;
    bookings: Array<Record<string, any>>;
    baggage: BaggageRecord[];
  } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const list = await api.opsFlights({
        status: statusFilter || undefined,
        q: query || undefined,
      });
      setFlights(list);
      const g: Record<string, string> = {};
      const t: Record<string, string> = {};
      const b: Record<string, string> = {};
      list.forEach((f) => {
        g[f.flight_number] = f.gate;
        t[f.flight_number] = f.terminal;
        b[f.flight_number] = f.boarding_status || 'NOT_STARTED';
      });
      setGateDraft(g);
      setTerminalDraft(t);
      setBoardingDraft(b);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load airline flights.');
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, statusFilter]);

  const handleSaveDetails = async (f: Flight, newStatus?: string) => {
    setFeedback(null);
    setError(null);
    try {
      await api.opsUpdateFlight(f.flight_number, {
        gate: gateDraft[f.flight_number],
        terminal: terminalDraft[f.flight_number],
        boarding_status: boardingDraft[f.flight_number],
        ...(newStatus ? { status: newStatus } : {}),
      });
      setFeedback(`Updated flight ${f.flight_number} gate, terminal, or status.`);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update flight.');
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);
    setError(null);
    try {
      await api.opsCreateFlight({
        flight_number: newFlight.flight_number.trim().toUpperCase(),
        origin_code: newFlight.origin_code,
        destination_code: newFlight.destination_code,
        scheduled_departure: new Date(newFlight.scheduled_departure).toISOString(),
        scheduled_arrival: new Date(newFlight.scheduled_arrival).toISOString(),
        terminal: newFlight.terminal,
        gate: newFlight.gate,
        aircraft_type: newFlight.aircraft_type,
        base_fare: Number(newFlight.base_fare),
        seat_count: Number(newFlight.seat_count),
        stops: 0,
      });
      setShowCreate(false);
      setFeedback(`Created flight ${newFlight.flight_number.toUpperCase()} for your airline.`);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create flight.');
    }
  };

  const openDetails = async (fn: string) => {
    try {
      setSelectedDetails(await api.opsFlightDetails(fn));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load flight details.');
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '10px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <PlaneTakeoff size={20} color="var(--navy-900)" />
            <h2 style={{ margin: 0, fontSize: '20px' }}>Airline Flight Management</h2>
          </div>
          <button className="btn btn-primary" onClick={() => setShowCreate((v) => !v)}>
            <Plus size={15} /> Create Flight
          </button>
        </div>

        <div className="grid grid-3" style={{ marginTop: '14px' }}>
          <div>
            <label className="label">Search Flight / Route / Gate</label>
            <div style={{ display: 'flex', gap: '8px' }}>
              <input
                className="input"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Flight number, TRV, DEL, Gate..."
              />
              <button className="btn btn-outline" onClick={() => void load()}>
                <Search size={14} /> Search
              </button>
            </div>
          </div>
          <div>
            <label className="label">Filter Status</label>
            <select
              className="select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All Statuses</option>
              <option value="ON_TIME">ON_TIME</option>
              <option value="BOARDING">BOARDING</option>
              <option value="DEPARTED">DEPARTED</option>
              <option value="LANDED">LANDED</option>
              <option value="DELAYED">DELAYED</option>
              <option value="CANCELLED">CANCELLED</option>
            </select>
          </div>
        </div>

        {feedback && (
          <div className="alert-banner alert-sky" style={{ marginTop: '14px', marginBottom: 0 }}>
            {feedback}
          </div>
        )}
        {error && (
          <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>
            {error}
          </div>
        )}

        {showCreate && (
          <form
            onSubmit={handleCreate}
            className="grid grid-4"
            style={{
              marginTop: '16px',
              padding: '16px',
              borderRadius: '12px',
              background: 'var(--slate-50)',
              border: '1px solid var(--slate-200)',
            }}
          >
            <div>
              <label className="label">Flight Number</label>
              <input
                className="input"
                required
                placeholder="e.g. AI777 or 6E912"
                value={newFlight.flight_number}
                onChange={(e) => setNewFlight({ ...newFlight, flight_number: e.target.value })}
              />
            </div>
            <div>
              <label className="label">Origin Airport</label>
              <select
                className="select"
                value={newFlight.origin_code}
                onChange={(e) => setNewFlight({ ...newFlight, origin_code: e.target.value })}
              >
                {['TRV', 'DEL', 'BOM', 'BLR', 'DXB'].map((a) => (
                  <option key={a} value={a}>{a}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Destination Airport</label>
              <select
                className="select"
                value={newFlight.destination_code}
                onChange={(e) => setNewFlight({ ...newFlight, destination_code: e.target.value })}
              >
                {['DEL', 'TRV', 'BOM', 'BLR', 'DXB'].map((a) => (
                  <option key={a} value={a}>{a}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Aircraft</label>
              <input
                className="input"
                value={newFlight.aircraft_type}
                onChange={(e) => setNewFlight({ ...newFlight, aircraft_type: e.target.value })}
              />
            </div>
            <div>
              <label className="label">Scheduled Departure</label>
              <input
                className="input"
                type="datetime-local"
                required
                value={newFlight.scheduled_departure}
                onChange={(e) => setNewFlight({ ...newFlight, scheduled_departure: e.target.value })}
              />
            </div>
            <div>
              <label className="label">Scheduled Arrival</label>
              <input
                className="input"
                type="datetime-local"
                required
                value={newFlight.scheduled_arrival}
                onChange={(e) => setNewFlight({ ...newFlight, scheduled_arrival: e.target.value })}
              />
            </div>
            <div>
              <label className="label">Terminal & Gate</label>
              <div style={{ display: 'flex', gap: '6px' }}>
                <input
                  className="input"
                  value={newFlight.terminal}
                  onChange={(e) => setNewFlight({ ...newFlight, terminal: e.target.value })}
                  placeholder="T1"
                />
                <input
                  className="input"
                  value={newFlight.gate}
                  onChange={(e) => setNewFlight({ ...newFlight, gate: e.target.value })}
                  placeholder="B6"
                />
              </div>
            </div>
            <div>
              <label className="label">Seat Capacity / Base Fare ($)</label>
              <div style={{ display: 'flex', gap: '6px' }}>
                <input
                  className="input"
                  type="number"
                  min={4}
                  max={60}
                  value={newFlight.seat_count}
                  onChange={(e) => setNewFlight({ ...newFlight, seat_count: Number(e.target.value) })}
                />
                <input
                  className="input"
                  type="number"
                  min={50}
                  value={newFlight.base_fare}
                  onChange={(e) => setNewFlight({ ...newFlight, base_fare: Number(e.target.value) })}
                />
              </div>
            </div>
            <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <button className="btn btn-outline" type="button" onClick={() => setShowCreate(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" type="submit">
                Save Flight to Airline Schedule
              </button>
            </div>
          </form>
        )}
      </div>

      <div className="card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Flight & Aircraft</th>
                <th>Route</th>
                <th>Schedule / Est.</th>
                <th>Terminal & Gate</th>
                <th>Boarding Status</th>
                <th>Status</th>
                <th>Seats</th>
                <th>Controls</th>
              </tr>
            </thead>
            <tbody>
              {flights.map((f) => (
                <tr key={f.id}>
                  <td>
                    <div style={{ fontWeight: 700 }}>{f.flight_number}</div>
                    <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>{f.aircraft_type}</div>
                  </td>
                  <td>
                    {f.origin_code} → {f.destination_code}
                  </td>
                  <td>
                    <div>
                      {formatTime(f.scheduled_departure)} → {formatTime(f.scheduled_arrival)}
                    </div>
                    <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                      Est: {formatTime(f.estimated_departure)} (+{f.delay_minutes}m)
                    </div>
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <input
                        className="input"
                        style={{ width: '56px', padding: '5px 8px' }}
                        value={terminalDraft[f.flight_number] || f.terminal}
                        onChange={(e) =>
                          setTerminalDraft({ ...terminalDraft, [f.flight_number]: e.target.value })
                        }
                      />
                      <input
                        className="input"
                        style={{ width: '64px', padding: '5px 8px' }}
                        value={gateDraft[f.flight_number] || f.gate}
                        onChange={(e) =>
                          setGateDraft({ ...gateDraft, [f.flight_number]: e.target.value })
                        }
                      />
                    </div>
                  </td>
                  <td>
                    <select
                      className="select"
                      style={{ minWidth: '130px', padding: '5px 8px' }}
                      value={boardingDraft[f.flight_number] || 'NOT_STARTED'}
                      onChange={(e) =>
                        setBoardingDraft({ ...boardingDraft, [f.flight_number]: e.target.value })
                      }
                    >
                      <option value="NOT_STARTED">NOT_STARTED</option>
                      <option value="BOARDING">BOARDING</option>
                      <option value="FINAL_CALL">FINAL_CALL</option>
                      <option value="GATE_CLOSED">GATE_CLOSED</option>
                      <option value="DEPARTED">DEPARTED</option>
                      <option value="LANDED">LANDED</option>
                    </select>
                  </td>
                  <td>
                    <StatusBadge status={f.status} />
                  </td>
                  <td>
                    {f.available_seats} / {f.total_seats}
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                      <button
                        className="btn btn-primary"
                        style={{ padding: '5px 9px', fontSize: '12px' }}
                        onClick={() => void handleSaveDetails(f)}
                      >
                        Save Gate/Board
                      </button>
                      <button
                        className="btn btn-outline"
                        style={{ padding: '5px 9px', fontSize: '12px' }}
                        onClick={() => void handleSaveDetails(f, 'DEPARTED')}
                      >
                        Departed
                      </button>
                      <button
                        className="btn btn-outline"
                        style={{ padding: '5px 9px', fontSize: '12px' }}
                        onClick={() => void handleSaveDetails(f, 'LANDED')}
                      >
                        Landed
                      </button>
                      <button
                        className="btn btn-sky"
                        style={{ padding: '5px 9px', fontSize: '12px' }}
                        onClick={() => void openDetails(f.flight_number)}
                      >
                        <Eye size={13} /> Manifest
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {selectedDetails && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <h3 style={{ margin: 0 }}>
              Flight Manifest & Baggage: {selectedDetails.flight.flight_number} (
              {selectedDetails.flight.origin_code} → {selectedDetails.flight.destination_code})
            </h3>
            <button className="btn btn-outline" onClick={() => setSelectedDetails(null)}>
              <X size={15} /> Close
            </button>
          </div>
          <div className="grid grid-2">
            <div>
              <h4>Passengers ({selectedDetails.bookings.length})</h4>
              {selectedDetails.bookings.length === 0 ? (
                <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>No bookings on this flight yet.</div>
              ) : (
                <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '13px', display: 'grid', gap: '6px' }}>
                  {selectedDetails.bookings.map((b) => (
                    <li key={b.booking_id}>
                      <strong>{b.pnr}</strong> — {b.passenger_name} (Seat {b.seat_number} •{' '}
                      {b.booking_status} • {b.checkin_status})
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <h4>Checked Baggage ({selectedDetails.baggage.length})</h4>
              {selectedDetails.baggage.length === 0 ? (
                <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>No baggage tags tracked on this flight.</div>
              ) : (
                <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '13px', display: 'grid', gap: '6px' }}>
                  {selectedDetails.baggage.map((bg) => (
                    <li key={bg.baggage_tag}>
                      <span className="mono">{bg.baggage_tag}</span> ({bg.pnr}) — {bg.current_stage} @{' '}
                      {bg.current_location} ({formatDateTime(bg.last_scan)})
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

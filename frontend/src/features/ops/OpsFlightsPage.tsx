import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle,
  Edit3,
  Globe,
  PlaneTakeoff,
  Plus,
  Users,
  X,
  XCircle,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { StaffFlightSearchBar, type StaffFlightSearchOverrides } from './StaffFlightSearchBar';
import { formatDateTime, formatTime } from '../../utils/format';
import type { Airport, BaggageRecord, Flight } from '../../types';

function toLocalInput(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const OpsFlightsPage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const navigate = useNavigate();
  const [flights, setFlights] = useState<Flight[]>([]);
  const [airports, setAirports] = useState<Airport[]>([]);
  const [origin, setOrigin] = useState('');
  const [destination, setDestination] = useState('');
  const [date, setDate] = useState('');
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [searching, setSearching] = useState(false);
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Create Flight modal
  const [showCreate, setShowCreate] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newFlight, setNewFlight] = useState({
    flight_number: '',
    origin_code: 'TRV',
    destination_code: 'DEL',
    scheduled_departure: new Date(Date.now() + 3 * 3600 * 1000).toISOString().slice(0, 16),
    scheduled_arrival: new Date(Date.now() + 6 * 3600 * 1000).toISOString().slice(0, 16),
    terminal: 'T1',
    gate: 'A4',
    aircraft_type: 'Airbus A321neo',
    base_fare: 165,
    seat_count: 16,
  });

  // Edit / Delay / Cancel modal
  const [editing, setEditing] = useState<Flight | null>(null);
  const [editMode, setEditMode] = useState<'EDIT' | 'DELAY' | 'CANCEL'>('EDIT');
  const [editStatus, setEditStatus] = useState<Flight['status']>('ON_TIME');
  const [editBoarding, setEditBoarding] = useState<string>('NOT_STARTED');
  const [editGate, setEditGate] = useState('');
  const [editTerminal, setEditTerminal] = useState('');
  const [editSchedDep, setEditSchedDep] = useState('');
  const [editSchedArr, setEditSchedArr] = useState('');
  const [editEstDep, setEditEstDep] = useState('');
  const [editEstArr, setEditEstArr] = useState('');
  const [editDelay, setEditDelay] = useState(120);
  const [editReason, setEditReason] = useState('');
  const [saving, setSaving] = useState(false);

  // Passengers / details modal
  const [selectedDetails, setSelectedDetails] = useState<{
    flight: Flight;
    bookings: Array<Record<string, any>>;
    baggage: BaggageRecord[];
  } | null>(null);

  // Two tabs: Active Schedule (all airline flights) + Cached OAG Live Feed (10 real flights)
  const [activeTab, setActiveTab] = useState<'schedule' | 'oag'>('schedule');
  const [extOrigin, setExtOrigin] = useState('');
  const [extDest, setExtDest] = useState('');
  const [extFlights, setExtFlights] = useState<
    Array<Flight & { already_synced?: boolean; db_status?: string | null }>
  >([]);
  const [extEnabled, setExtEnabled] = useState(true);
  const [extLoading, setExtLoading] = useState(false);
  const [syncingOag, setSyncingOag] = useState(false);

  const load = async (overrides?: {
    origin?: string;
    destination?: string;
    date?: string;
    status?: string;
    q?: string;
  }) => {
    const o = overrides?.origin !== undefined ? overrides.origin : origin;
    const d = overrides?.destination !== undefined ? overrides.destination : destination;
    const dt = overrides?.date !== undefined ? overrides.date : date;
    const st = overrides?.status !== undefined ? overrides.status : statusFilter;
    const kw = overrides?.q !== undefined ? overrides.q : query;
    try {
      setError(null);
      const [list, aps] = await Promise.all([
        api.opsFlights({
          origin: o || undefined,
          destination: d || undefined,
          date: dt || undefined,
          status: st || undefined,
          q: kw || undefined,
          include_oag: Boolean(o && d),
        }),
        airports.length ? Promise.resolve(airports) : api.getAirports().catch(() => []),
      ]);
      setFlights(list);
      if (aps.length && !airports.length) setAirports(aps);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load airline flights.');
    } finally {
      setLoading(false);
      setSearching(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, statusFilter]);

  const handleFetchFlights = async (overrides?: StaffFlightSearchOverrides) => {
    setSearching(true);
    setFeedback(null);
    await load(overrides);
  };

  const handleResetFilters = async () => {
    setOrigin('');
    setDestination('');
    setDate('');
    setStatusFilter('');
    setQuery('');
    setSearching(true);
    setFeedback(null);
    await load({ origin: '', destination: '', date: '', status: '', q: '' });
  };

  const openModal = (f: Flight, mode: 'EDIT' | 'DELAY' | 'CANCEL') => {
    setEditing(f);
    setEditMode(mode);
    setEditGate(f.gate || '');
    setEditTerminal(f.terminal || '');
    setEditBoarding(f.boarding_status || 'NOT_STARTED');
    setEditSchedDep(toLocalInput(f.scheduled_departure));
    setEditSchedArr(toLocalInput(f.scheduled_arrival));

    if (mode === 'DELAY') {
      const mins = f.delay_minutes > 0 ? f.delay_minutes : 120;
      setEditStatus('DELAYED');
      setEditDelay(mins);
      const baseDep = new Date(f.scheduled_departure).getTime();
      const baseArr = new Date(f.scheduled_arrival).getTime();
      setEditEstDep(toLocalInput(new Date(baseDep + mins * 60_000).toISOString()));
      setEditEstArr(toLocalInput(new Date(baseArr + mins * 60_000).toISOString()));
      setEditReason(f.disruption_reason || 'Late inbound aircraft arrival');
    } else if (mode === 'CANCEL') {
      setEditStatus('CANCELLED');
      setEditDelay(0);
      setEditEstDep(toLocalInput(f.estimated_departure));
      setEditEstArr(toLocalInput(f.estimated_arrival));
      setEditReason(f.disruption_reason || 'Operational cancellation issued by Airline Operations');
    } else {
      setEditStatus(f.status);
      setEditDelay(f.delay_minutes);
      setEditEstDep(toLocalInput(f.estimated_departure));
      setEditEstArr(toLocalInput(f.estimated_arrival));
      setEditReason(f.disruption_reason || '');
    }
  };

  const applyDelayMinutes = (mins: number) => {
    setEditDelay(mins);
    if (!editing) return;
    const baseDep = new Date(editing.scheduled_departure).getTime();
    const baseArr = new Date(editing.scheduled_arrival).getTime();
    setEditEstDep(toLocalInput(new Date(baseDep + mins * 60_000).toISOString()));
    setEditEstArr(toLocalInput(new Date(baseArr + mins * 60_000).toISOString()));
  };

  const handleSaveModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setSaving(true);
    setFeedback(null);
    setError(null);
    try {
      if (editMode === 'DELAY' || editMode === 'CANCEL' || editStatus === 'DELAYED' || editStatus === 'CANCELLED' || (editStatus === 'ON_TIME' && editing.status !== 'ON_TIME')) {
        const res = await api.opsDisruptFlight(editing.flight_number, {
          status: editStatus,
          delay_minutes: editStatus === 'DELAYED' ? Number(editDelay) : 0,
          disruption_reason: editReason.trim() || undefined,
          estimated_departure:
            editStatus === 'DELAYED' && editEstDep ? new Date(editEstDep).toISOString() : undefined,
          estimated_arrival:
            editStatus === 'DELAYED' && editEstArr ? new Date(editEstArr).toISOString() : undefined,
          gate: editGate,
          terminal: editTerminal,
          trigger_recovery: editStatus === 'DELAYED' || editStatus === 'CANCELLED',
        });
        const notifCount = (res as Flight & { affected_notifications_sent?: number })
          .affected_notifications_sent;
        setFeedback(
          editStatus === 'DELAYED' || editStatus === 'CANCELLED'
            ? `Flight ${editing.flight_number} marked ${editStatus}. ${notifCount ?? 0} passenger notification(s) sent & recovery options prepared.`
            : `Flight ${editing.flight_number} restored to ON TIME.`
        );
      } else {
        await api.opsUpdateFlight(editing.flight_number, {
          status: editStatus,
          boarding_status: editBoarding,
          gate: editGate,
          terminal: editTerminal,
          scheduled_departure: editSchedDep ? new Date(editSchedDep).toISOString() : undefined,
          scheduled_arrival: editSchedArr ? new Date(editSchedArr).toISOString() : undefined,
          estimated_departure: editEstDep ? new Date(editEstDep).toISOString() : undefined,
          estimated_arrival: editEstArr ? new Date(editEstArr).toISOString() : undefined,
        });
        setFeedback(`Updated flight ${editing.flight_number} schedule and gate details.`);
      }
      setEditing(null);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save flight updates.');
    } finally {
      setSaving(false);
    }
  };

  const handleQuickRestore = async (f: Flight) => {
    setFeedback(null);
    setError(null);
    try {
      await api.opsDisruptFlight(f.flight_number, {
        status: 'ON_TIME',
        delay_minutes: 0,
        trigger_recovery: false,
      });
      setFeedback(`Restored flight ${f.flight_number} to ON TIME.`);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to restore flight.');
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setFeedback(null);
    setError(null);
    try {
      const created = await api.opsCreateFlight({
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
      setNewFlight((prev) => ({ ...prev, flight_number: '' }));
      setFeedback(`Created simulated flight ${created.flight_number} (${created.origin_code} → ${created.destination_code}).`);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create flight.');
    } finally {
      setCreating(false);
    }
  };

  const openDetails = async (fn: string) => {
    try {
      setSelectedDetails(await api.opsFlightDetails(fn));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load passenger manifest.');
    }
  };

  const loadExternalOag = async (orig?: string, dest?: string) => {
    setExtLoading(true);
    try {
      const res = await api.opsExternalFlights({
        origin: orig?.trim() || undefined,
        destination: dest?.trim() || undefined,
        limit: 10,
      });
      setExtEnabled(res.enabled);
      setExtFlights(res.flights || []);
    } catch {
      setExtFlights([]);
    } finally {
      setExtLoading(false);
    }
  };

  const handleSyncOag = async () => {
    setSyncingOag(true);
    setFeedback(null);
    setError(null);
    try {
      const res = await api.opsSyncOagFlights(10);
      setFeedback(`Synced ${res.synced_count} cached real OAG flights into bookable & manageable schedule.`);
      await Promise.all([load(), loadExternalOag(extOrigin, extDest)]);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sync OAG flights.');
    } finally {
      setSyncingOag(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="ops-header">
        <div>
          <h1 style={{ margin: '0 0 4px', fontSize: '22px', color: 'var(--navy-900)' }}>
            Flight Management
          </h1>
          <div className="ops-muted">
            Create demo flights, manage schedules, and trigger delays or cancellations with live
            passenger alerts
          </div>
        </div>
        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <button
            className={`btn ${activeTab === 'schedule' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setActiveTab('schedule')}
          >
            Airline Schedule ({flights.length})
          </button>
          <button
            className={`btn ${activeTab === 'oag' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => {
              setActiveTab('oag');
              if (extFlights.length === 0) void loadExternalOag(extOrigin, extDest);
            }}
          >
            <Globe size={15} /> Live OAG Feed (10 Cached)
          </button>
          <button className="btn btn-outline" onClick={() => setShowCreate(true)}>
            <Plus size={15} /> Create Demo Flight
          </button>
        </div>
      </div>

      {feedback && <div className="alert-banner alert-sky">{feedback}</div>}
      {error && <div className="alert-banner alert-red">{error}</div>}

      {/* Tab 2: Live OAG Cache (10 Real Flights) */}
      {activeTab === 'oag' && (
        <div className="card">
          <div className="ops-header" style={{ marginBottom: '12px' }}>
            <div>
              <h2 className="ops-section-title">
                Cached Live OAG Flights (Up to 10 Real Flights)
              </h2>
              <div className="ops-muted">
                Real airline schedules synced to your operations schedule so passengers can book and
                staff can manage delays or cancellations.
              </div>
            </div>
            <button className="btn btn-primary" disabled={syncingOag} onClick={() => void handleSyncOag()}>
              {syncingOag ? 'Syncing 10 Flights...' : 'Sync All 10 OAG Flights to Schedule'}
            </button>
          </div>
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginBottom: '14px' }}>
            <input
              className="input"
              style={{ maxWidth: '150px' }}
              value={extOrigin}
              onChange={(e) => setExtOrigin(e.target.value.toUpperCase())}
              placeholder="Origin (optional)"
            />
            <input
              className="input"
              style={{ maxWidth: '150px' }}
              value={extDest}
              onChange={(e) => setExtDest(e.target.value.toUpperCase())}
              placeholder="Dest (optional)"
            />
            <button
              className="btn btn-sm btn-outline"
              onClick={() => void loadExternalOag(extOrigin, extDest)}
            >
              {extLoading ? 'Loading...' : 'Fetch Cached OAG'}
            </button>
            {(extOrigin || extDest) && (
              <button
                className="btn btn-sm btn-outline"
                onClick={() => {
                  setExtOrigin('');
                  setExtDest('');
                  void loadExternalOag('', '');
                }}
              >
                Airline Default (10 Flights)
              </button>
            )}
          </div>
          {!extEnabled ? (
            <div className="ops-muted">OAG integration is currently disabled in server config.</div>
          ) : extLoading ? (
            <div className="ops-muted" style={{ padding: '24px', textAlign: 'center' }}>
              Loading cached OAG Flight Info schedules...
            </div>
          ) : extFlights.length === 0 ? (
            <div className="ops-muted" style={{ padding: '24px', textAlign: 'center' }}>
              No external OAG schedules returned for this filter.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Flight</th>
                    <th>Route</th>
                    <th>Departure → Arrival</th>
                    <th>Aircraft</th>
                    <th>Booked</th>
                    <th>Sync &amp; Operational Status</th>
                  </tr>
                </thead>
                <tbody>
                  {extFlights.map((ef) => {
                    const matched = flights.find((fl) => fl.flight_number === ef.flight_number);
                    return (
                      <tr key={ef.id}>
                        <td>
                          <strong>{ef.flight_number}</strong>{' '}
                          <span className="badge badge-sky" style={{ fontSize: '10px' }}>
                            OAG LIVE
                          </span>
                        </td>
                        <td>
                          <strong>
                            {ef.origin_code} → {ef.destination_code}
                          </strong>
                        </td>
                        <td>
                          {formatTime(ef.scheduled_departure)} → {formatTime(ef.scheduled_arrival)}
                          <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                            {formatDateTime(ef.scheduled_departure)}
                          </div>
                        </td>
                        <td>{ef.aircraft_type}</td>
                        <td>{matched?.booked_passengers ?? ef.booked_passengers ?? 0} booked</td>
                        <td>
                          {matched || ef.already_synced ? (
                            <div style={{ display: 'flex', gap: '6px', alignItems: 'center', flexWrap: 'wrap' }}>
                              <StatusBadge status={matched?.status || ef.db_status || 'ON_TIME'} />
                              <span className="badge badge-green">SYNCED &amp; BOOKABLE</span>
                              {matched && (
                                <button
                                  className="btn btn-sm btn-amber"
                                  onClick={() => openModal(matched, 'DELAY')}
                                >
                                  Simulate Delay
                                </button>
                              )}
                            </div>
                          ) : (
                            <span className="badge badge-slate">CACHED OAG FEED</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Tab 1: Main Flights List */}
      {activeTab === 'schedule' && (
      <div className="card">
        <StaffFlightSearchBar
          airports={airports}
          origin={origin}
          destination={destination}
          date={date}
          status={statusFilter}
          query={query}
          showAdvanced={true}
          loading={searching}
          onOriginChange={setOrigin}
          onDestinationChange={setDestination}
          onDateChange={setDate}
          onStatusChange={setStatusFilter}
          onQueryChange={setQuery}
          onSearch={(overrides) => void handleFetchFlights(overrides)}
          onReset={() => void handleResetFilters()}
        />

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '8px',
            marginBottom: '12px',
          }}
        >
          <span className="ops-muted">
            {origin && destination ? (
              <>
                Showing <strong>{flights.length}</strong> flight(s) for{' '}
                <strong>
                  {origin} → {destination}
                </strong>
                {date ? ` on ${date}` : ''}
              </>
            ) : (
              <>Showing {flights.length} airline flight(s)</>
            )}
          </span>
          <span className="badge badge-slate">OAG + AIRLINE SCHEDULE</span>
        </div>

        {loading ? (
          <div style={{ padding: '28px', textAlign: 'center', color: 'var(--slate-500)' }}>
            Loading flights...
          </div>
        ) : flights.length === 0 ? (
          <div style={{ padding: '32px', textAlign: 'center', color: 'var(--slate-500)' }}>
            No flights matched your filter.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Flight</th>
                  <th>Route</th>
                  <th>Schedule</th>
                  <th>Gate / Terminal</th>
                  <th>Seats &amp; Booked</th>
                  <th>Status</th>
                  <th>Operations Actions</th>
                </tr>
              </thead>
              <tbody>
                {flights.map((f) => (
                  <tr key={f.id}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <PlaneTakeoff size={14} color="var(--navy-900)" />
                        <strong>{f.flight_number}</strong>
                      </div>
                      <div style={{ fontSize: '11px', marginTop: '3px' }}>
                        <span
                          className={`badge ${f.is_live_external || f.data_source?.startsWith('OAG') ? 'badge-sky' : 'badge-slate'}`}
                          style={{ fontSize: '10px', padding: '2px 7px' }}
                        >
                          {f.is_live_external || f.data_source?.startsWith('OAG')
                            ? 'OAG Live Data'
                            : 'Simulated Demo'}
                        </span>
                      </div>
                    </td>
                    <td>
                      <strong>
                        {f.origin_code} → {f.destination_code}
                      </strong>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {f.origin_city} → {f.destination_city}
                      </div>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>
                        {formatTime(f.estimated_departure)} → {formatTime(f.estimated_arrival)}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {f.delay_minutes > 0
                          ? `Orig ${formatTime(f.scheduled_departure)} • +${f.delay_minutes}m`
                          : formatDateTime(f.scheduled_departure)}
                      </div>
                    </td>
                    <td>
                      <strong>{f.terminal}</strong> • Gate {f.gate}
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                        {f.boarding_status?.replaceAll('_', ' ') || 'NOT STARTED'}
                      </div>
                    </td>
                    <td>
                      <div>
                        <strong>{f.available_seats}</strong> / {f.total_seats} open
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {f.booked_passengers ?? 0} booked
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={f.status} />
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        <button
                          className="btn btn-sm btn-outline"
                          onClick={() => openModal(f, 'EDIT')}
                          title="Edit flight details & status"
                        >
                          <Edit3 size={13} /> Edit
                        </button>
                        <button
                          className="btn btn-sm btn-amber"
                          onClick={() => openModal(f, 'DELAY')}
                          title="Mark flight delayed and notify passengers"
                        >
                          <AlertTriangle size={13} /> Delay
                        </button>
                        {f.status !== 'CANCELLED' && (
                          <button
                            className="btn btn-sm btn-danger"
                            onClick={() => openModal(f, 'CANCEL')}
                            title="Cancel flight and notify passengers"
                          >
                            <XCircle size={13} /> Cancel
                          </button>
                        )}
                        {(f.status === 'DELAYED' || f.status === 'CANCELLED') && (
                          <button
                            className="btn btn-sm btn-success"
                            onClick={() => void handleQuickRestore(f)}
                            title="Restore flight to ON TIME"
                          >
                            <CheckCircle size={13} /> Restore
                          </button>
                        )}
                        <button
                          className="btn btn-sm btn-outline"
                          onClick={() => void openDetails(f.flight_number)}
                        >
                          <Users size={13} /> Passengers
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      )}

      {/* Create Demo Flight Modal */}
      {showCreate && (
        <div className="ops-modal-backdrop" onClick={() => setShowCreate(false)}>
          <div className="ops-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ops-header" style={{ marginBottom: '16px' }}>
              <div>
                <h3 className="ops-section-title">Create Simulated Demo Flight</h3>
                <div className="ops-muted">
                  Added directly to your airline&apos;s live schedule and bookable by passengers
                </div>
              </div>
              <button className="btn btn-sm btn-outline" onClick={() => setShowCreate(false)}>
                <X size={15} />
              </button>
            </div>

            <form onSubmit={handleCreate} className="grid grid-2">
              <div>
                <label className="label">Flight Number</label>
                <input
                  className="input"
                  placeholder="e.g. AI915"
                  value={newFlight.flight_number}
                  onChange={(e) => setNewFlight({ ...newFlight, flight_number: e.target.value })}
                  required
                />
              </div>
              <div>
                <label className="label">Aircraft Type</label>
                <input
                  className="input"
                  value={newFlight.aircraft_type}
                  onChange={(e) => setNewFlight({ ...newFlight, aircraft_type: e.target.value })}
                  required
                />
              </div>
              <div>
                <label className="label">Origin Airport</label>
                {airports.length > 0 ? (
                  <select
                    className="select"
                    value={newFlight.origin_code}
                    onChange={(e) => setNewFlight({ ...newFlight, origin_code: e.target.value })}
                  >
                    {airports.map((a) => (
                      <option key={a.code} value={a.code}>
                        {a.code} — {a.city}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    className="input"
                    maxLength={3}
                    value={newFlight.origin_code}
                    onChange={(e) =>
                      setNewFlight({ ...newFlight, origin_code: e.target.value.toUpperCase() })
                    }
                    required
                  />
                )}
              </div>
              <div>
                <label className="label">Destination Airport</label>
                {airports.length > 0 ? (
                  <select
                    className="select"
                    value={newFlight.destination_code}
                    onChange={(e) =>
                      setNewFlight({ ...newFlight, destination_code: e.target.value })
                    }
                  >
                    {airports.map((a) => (
                      <option key={a.code} value={a.code}>
                        {a.code} — {a.city}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    className="input"
                    maxLength={3}
                    value={newFlight.destination_code}
                    onChange={(e) =>
                      setNewFlight({ ...newFlight, destination_code: e.target.value.toUpperCase() })
                    }
                    required
                  />
                )}
              </div>
              <div>
                <label className="label">Scheduled Departure</label>
                <input
                  className="input"
                  type="datetime-local"
                  value={newFlight.scheduled_departure}
                  onChange={(e) =>
                    setNewFlight({ ...newFlight, scheduled_departure: e.target.value })
                  }
                  required
                />
              </div>
              <div>
                <label className="label">Scheduled Arrival</label>
                <input
                  className="input"
                  type="datetime-local"
                  value={newFlight.scheduled_arrival}
                  onChange={(e) =>
                    setNewFlight({ ...newFlight, scheduled_arrival: e.target.value })
                  }
                  required
                />
              </div>
              <div>
                <label className="label">Available Seats (4–60)</label>
                <input
                  className="input"
                  type="number"
                  min={4}
                  max={60}
                  value={newFlight.seat_count}
                  onChange={(e) =>
                    setNewFlight({ ...newFlight, seat_count: Number(e.target.value) })
                  }
                  required
                />
              </div>
              <div className="grid grid-2" style={{ gap: '10px' }}>
                <div>
                  <label className="label">Terminal</label>
                  <input
                    className="input"
                    value={newFlight.terminal}
                    onChange={(e) => setNewFlight({ ...newFlight, terminal: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="label">Gate</label>
                  <input
                    className="input"
                    value={newFlight.gate}
                    onChange={(e) => setNewFlight({ ...newFlight, gate: e.target.value })}
                    required
                  />
                </div>
              </div>
              <div
                style={{
                  gridColumn: '1 / -1',
                  display: 'flex',
                  justifyContent: 'flex-end',
                  gap: '10px',
                  marginTop: '6px',
                }}
              >
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={() => setShowCreate(false)}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={creating}>
                  {creating ? 'Creating...' : 'Save Demo Flight'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit / Delay / Cancel Modal */}
      {editing && (
        <div className="ops-modal-backdrop" onClick={() => setEditing(null)}>
          <div className="ops-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ops-header" style={{ marginBottom: '16px' }}>
              <div>
                <h3 className="ops-section-title">
                  {editMode === 'DELAY'
                    ? `Delay Flight ${editing.flight_number}`
                    : editMode === 'CANCEL'
                      ? `Cancel Flight ${editing.flight_number}`
                      : `Edit Flight ${editing.flight_number}`}
                </h3>
                <div className="ops-muted">
                  {editing.origin_code} → {editing.destination_code} •{' '}
                  {editing.booked_passengers ?? 0} passenger(s) booked
                </div>
              </div>
              <button className="btn btn-sm btn-outline" onClick={() => setEditing(null)}>
                <X size={15} />
              </button>
            </div>

            <form onSubmit={handleSaveModal} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <div className="grid grid-2">
                <div>
                  <label className="label">Operational Status</label>
                  <select
                    className="select"
                    value={editStatus}
                    onChange={(e) => setEditStatus(e.target.value as Flight['status'])}
                  >
                    <option value="ON_TIME">ON TIME</option>
                    <option value="BOARDING">BOARDING</option>
                    <option value="DEPARTED">DEPARTED</option>
                    <option value="DELAYED">DELAYED</option>
                    <option value="CANCELLED">CANCELLED</option>
                    <option value="LANDED">LANDED</option>
                  </select>
                </div>
                <div>
                  <label className="label">Boarding Status</label>
                  <select
                    className="select"
                    value={editBoarding}
                    onChange={(e) => setEditBoarding(e.target.value)}
                  >
                    <option value="NOT_STARTED">NOT STARTED</option>
                    <option value="BOARDING">BOARDING</option>
                    <option value="FINAL_CALL">FINAL CALL</option>
                    <option value="GATE_CLOSED">GATE CLOSED</option>
                    <option value="DEPARTED">DEPARTED</option>
                    <option value="LANDED">LANDED</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-2">
                <div>
                  <label className="label">Terminal</label>
                  <input
                    className="input"
                    value={editTerminal}
                    onChange={(e) => setEditTerminal(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label className="label">Gate</label>
                  <input
                    className="input"
                    value={editGate}
                    onChange={(e) => setEditGate(e.target.value)}
                    required
                  />
                </div>
              </div>

              {editMode === 'EDIT' && editStatus !== 'DELAYED' && editStatus !== 'CANCELLED' && (
                <div className="grid grid-2">
                  <div>
                    <label className="label">Scheduled Departure</label>
                    <input
                      className="input"
                      type="datetime-local"
                      value={editSchedDep}
                      onChange={(e) => setEditSchedDep(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="label">Scheduled Arrival</label>
                    <input
                      className="input"
                      type="datetime-local"
                      value={editSchedArr}
                      onChange={(e) => setEditSchedArr(e.target.value)}
                    />
                  </div>
                </div>
              )}

              {editStatus === 'DELAYED' && (
                <>
                  <div className="grid grid-2">
                    <div>
                      <label className="label">Delay Duration (minutes)</label>
                      <input
                        className="input"
                        type="number"
                        min={15}
                        max={1440}
                        value={editDelay}
                        onChange={(e) => applyDelayMinutes(Number(e.target.value) || 0)}
                        required
                      />
                    </div>
                    <div>
                      <label className="label">Quick Delay Presets</label>
                      <div style={{ display: 'flex', gap: '6px' }}>
                        {[60, 120, 180, 240].map((m) => (
                          <button
                            type="button"
                            key={m}
                            className="btn btn-sm btn-outline"
                            onClick={() => applyDelayMinutes(m)}
                          >
                            +{m}m
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                  <div className="grid grid-2">
                    <div>
                      <label className="label">Revised Departure Time</label>
                      <input
                        className="input"
                        type="datetime-local"
                        value={editEstDep}
                        onChange={(e) => setEditEstDep(e.target.value)}
                      />
                    </div>
                    <div>
                      <label className="label">Revised Arrival Time</label>
                      <input
                        className="input"
                        type="datetime-local"
                        value={editEstArr}
                        onChange={(e) => setEditEstArr(e.target.value)}
                      />
                    </div>
                  </div>
                </>
              )}

              {(editStatus === 'DELAYED' || editStatus === 'CANCELLED') && (
                <div>
                  <label className="label">Disruption Reason</label>
                  <input
                    className="input"
                    value={editReason}
                    onChange={(e) => setEditReason(e.target.value)}
                    placeholder="Reason communicated in passenger disruption alert"
                  />
                  <div
                    className="alert-banner alert-amber"
                    style={{ marginTop: '10px', marginBottom: 0, fontSize: '12px' }}
                  >
                    Marking this flight {editStatus} will alert all booked passengers and generate
                    alternative recovery offers for passenger approval.
                  </div>
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '4px' }}>
                <button type="button" className="btn btn-outline" onClick={() => setEditing(null)}>
                  Close
                </button>
                <button
                  type="submit"
                  className={`btn ${
                    editStatus === 'CANCELLED'
                      ? 'btn-danger'
                      : editStatus === 'DELAYED'
                        ? 'btn-amber'
                        : 'btn-primary'
                  }`}
                  disabled={saving}
                >
                  {saving ? 'Saving...' : 'Confirm & Save'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Passenger Bookings Modal for Selected Flight */}
      {selectedDetails && (
        <div className="ops-modal-backdrop" onClick={() => setSelectedDetails(null)}>
          <div className="ops-modal ops-modal-lg" onClick={(e) => e.stopPropagation()}>
            <div className="ops-header" style={{ marginBottom: '14px' }}>
              <div>
                <h3 className="ops-section-title">
                  {selectedDetails.flight.flight_number} • Passengers &amp; Baggage (
                  {selectedDetails.bookings.length})
                </h3>
                <div className="ops-muted">
                  {selectedDetails.flight.origin_code} → {selectedDetails.flight.destination_code} •{' '}
                  {selectedDetails.flight.terminal} / Gate {selectedDetails.flight.gate}
                </div>
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  className="btn btn-sm btn-primary"
                  onClick={() => {
                    const fn = selectedDetails.flight.flight_number;
                    setSelectedDetails(null);
                    navigate(`/ops/passengers?flight=${encodeURIComponent(fn)}`);
                  }}
                >
                  Open in Passengers &amp; Recovery
                </button>
                <button
                  className="btn btn-sm btn-outline"
                  onClick={() => setSelectedDetails(null)}
                >
                  <X size={15} />
                </button>
              </div>
            </div>

            {selectedDetails.bookings.length === 0 ? (
              <div className="ops-muted" style={{ padding: '24px 0', textAlign: 'center' }}>
                No passenger bookings on this flight yet.
              </div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>PNR</th>
                      <th>Passenger</th>
                      <th>Seat</th>
                      <th>Booking Status</th>
                      <th>Recovery Status</th>
                      <th>Baggage Tag</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedDetails.bookings.map((b) => (
                      <tr key={b.booking_id}>
                        <td className="mono">
                          <strong>{b.pnr}</strong>
                        </td>
                        <td>
                          <div style={{ fontWeight: 600 }}>{b.passenger_name}</div>
                          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                            {b.passenger_email}
                          </div>
                        </td>
                        <td>{b.seat_number}</td>
                        <td>
                          <StatusBadge status={b.booking_status} />
                        </td>
                        <td>
                          <StatusBadge status={b.recovery_status} />
                        </td>
                        <td className="mono" style={{ fontSize: '12px' }}>
                          {b.baggage_tag}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

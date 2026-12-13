import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle,
  Clock,
  Plane,
  SlidersHorizontal,
  Users,
  X,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { StaffFlightSearchBar, type StaffFlightSearchOverrides } from './StaffFlightSearchBar';
import { formatDateTime, formatTime } from '../../utils/format';
import type { Airport, Flight, OpsOverview } from '../../types';

function toLocalInput(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const OpsOverviewPage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const navigate = useNavigate();
  const [overview, setOverview] = useState<OpsOverview | null>(null);
  const [flights, setFlights] = useState<Flight[]>([]);
  const [airports, setAirports] = useState<Airport[]>([]);
  const [origin, setOrigin] = useState('');
  const [destination, setDestination] = useState('');
  const [date, setDate] = useState('');
  const [searching, setSearching] = useState(false);
  const [scheduleScope, setScheduleScope] = useState<'all' | 'oag' | 'today'>('all');
  const [syncingOag, setSyncingOag] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Quick-manage modal state
  const [managing, setManaging] = useState<Flight | null>(null);
  const [nextStatus, setNextStatus] = useState<Flight['status']>('DELAYED');
  const [delayMinutes, setDelayMinutes] = useState(120);
  const [reason, setReason] = useState('');
  const [estDep, setEstDep] = useState('');
  const [estArr, setEstArr] = useState('');
  const [saving, setSaving] = useState(false);

  const load = async (overrides?: { origin?: string; destination?: string; date?: string }) => {
    const o = overrides?.origin !== undefined ? overrides.origin : origin;
    const d = overrides?.destination !== undefined ? overrides.destination : destination;
    const dt = overrides?.date !== undefined ? overrides.date : date;
    try {
      setError(null);
      const [ov, fl, aps] = await Promise.all([
        api.opsOverview(),
        api.opsFlights({
          origin: o || undefined,
          destination: d || undefined,
          date: dt || undefined,
          include_oag: Boolean(o && d),
        }),
        airports.length ? Promise.resolve(airports) : api.getAirports().catch(() => []),
      ]);
      setOverview(ov);
      setFlights(fl);
      if (aps.length && !airports.length) setAirports(aps);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load airline operations overview.');
    } finally {
      setLoading(false);
      setSearching(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  const handleFetchRouteFlights = async (overrides?: StaffFlightSearchOverrides) => {
    setSearching(true);
    setScheduleScope('all');
    setFeedback(null);
    await load(overrides);
  };

  const handleResetFilters = async () => {
    setOrigin('');
    setDestination('');
    setDate('');
    setScheduleScope('all');
    setSearching(true);
    setFeedback(null);
    await load({ origin: '', destination: '', date: '' });
  };

  const todayLocalStr = new Date().toDateString();
  const todaysFlights = useMemo(
    () => flights.filter((f) => new Date(f.scheduled_departure).toDateString() === todayLocalStr),
    [flights, todayLocalStr]
  );
  const oagFlights = useMemo(
    () => flights.filter((f) => f.is_live_external || f.data_source?.startsWith('OAG')),
    [flights]
  );

  const displayedFlights = useMemo(() => {
    if (scheduleScope === 'today') return todaysFlights;
    if (scheduleScope === 'oag') return oagFlights;
    return flights;
  }, [scheduleScope, todaysFlights, oagFlights, flights]);

  const handleSyncOag = async () => {
    setSyncingOag(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await api.opsSyncOagFlights(10);
      setFeedback(`Synced ${res.synced_count} cached real OAG flights into your airline schedule.`);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sync live OAG flights.');
    } finally {
      setSyncingOag(false);
    }
  };

  const openManage = (f: Flight) => {
    setManaging(f);
    setNextStatus(f.status === 'ON_TIME' ? 'DELAYED' : f.status);
    const defaultDelay = f.delay_minutes > 0 ? f.delay_minutes : 120;
    setDelayMinutes(defaultDelay);
    setReason(f.disruption_reason || '');
    setEstDep(toLocalInput(f.estimated_departure));
    setEstArr(toLocalInput(f.estimated_arrival));
  };

  const applyDelayOffset = (mins: number) => {
    setDelayMinutes(mins);
    if (!managing) return;
    const baseDep = new Date(managing.scheduled_departure).getTime();
    const baseArr = new Date(managing.scheduled_arrival).getTime();
    setEstDep(toLocalInput(new Date(baseDep + mins * 60_000).toISOString()));
    setEstArr(toLocalInput(new Date(baseArr + mins * 60_000).toISOString()));
  };

  const handleQuickSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!managing) return;
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      await api.opsDisruptFlight(managing.flight_number, {
        status: nextStatus,
        delay_minutes: nextStatus === 'DELAYED' ? Number(delayMinutes) : 0,
        disruption_reason:
          nextStatus === 'ON_TIME'
            ? undefined
            : reason.trim() ||
              (nextStatus === 'CANCELLED'
                ? 'Operational cancellation issued by Airline Operations'
                : `Flight delayed by ${delayMinutes} minutes`),
        estimated_departure:
          nextStatus === 'DELAYED' && estDep ? new Date(estDep).toISOString() : undefined,
        estimated_arrival:
          nextStatus === 'DELAYED' && estArr ? new Date(estArr).toISOString() : undefined,
        trigger_recovery: nextStatus === 'DELAYED' || nextStatus === 'CANCELLED',
      });
      setFeedback(
        nextStatus === 'DELAYED' || nextStatus === 'CANCELLED'
          ? `Flight ${managing.flight_number} marked ${nextStatus}. Affected passengers have been notified and recovery options are ready.`
          : `Flight ${managing.flight_number} updated to ${nextStatus}.`
      );
      setManaging(null);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update flight status.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="ops-header">
        <div>
          <h1 style={{ margin: '0 0 4px', fontSize: '22px', color: 'var(--navy-900)' }}>
            {overview ? `${overview.airline_name} Operations Overview` : 'Operations Overview'}
          </h1>
          <div className="ops-muted">
            Today&apos;s flight schedule, disruption impact, and passenger recovery progress
          </div>
        </div>
        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <button className="btn btn-outline" disabled={syncingOag} onClick={() => void handleSyncOag()}>
            {syncingOag ? 'Syncing OAG...' : 'Sync 10 Live OAG Flights'}
          </button>
          <Link to="/ops/passengers" className="btn btn-outline">
            <Users size={15} /> Passengers &amp; Recovery
          </Link>
          <Link to="/ops/flights" className="btn btn-primary">
            Manage Flights <ArrowRight size={15} />
          </Link>
        </div>
      </div>

      {feedback && <div className="alert-banner alert-sky">{feedback}</div>}
      {error && <div className="alert-banner alert-red">{error}</div>}

      {/* Core 4 KPI Cards */}
      <div className="grid grid-4">
        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Today&apos;s Scheduled Flights</div>
          <div className="ops-kpi-value">
            {overview ? overview.flights_operating_today : '—'}
          </div>
          <div className="ops-kpi-sub">
            {overview
              ? `${overview.total_upcoming_flights} upcoming • ${overview.on_time_flights} ON TIME`
              : 'Loading schedule...'}
          </div>
        </div>

        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Delayed / Cancelled</div>
          <div
            className="ops-kpi-value"
            style={{
              color:
                overview && overview.delayed_flights + overview.cancelled_flights > 0
                  ? 'var(--amber-600)'
                  : 'var(--emerald-600)',
            }}
          >
            {overview ? `${overview.delayed_flights} / ${overview.cancelled_flights}` : '—'}
          </div>
          <div className="ops-kpi-sub">Active schedule disruptions</div>
        </div>

        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Passengers Booked / Affected</div>
          <div className="ops-kpi-value">
            {overview ? `${overview.passengers_booked} / ${overview.affected_passengers}` : '—'}
          </div>
          <div className="ops-kpi-sub">
            {overview && overview.affected_passengers > 0
              ? 'Disrupted passengers alerted'
              : 'All booked passengers on schedule'}
          </div>
        </div>

        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Rebooking Progress</div>
          <div className="ops-kpi-value" style={{ color: 'var(--sky-600)' }}>
            {overview ? overview.successful_rebookings : '—'}
          </div>
          <div className="ops-kpi-sub">
            {overview
              ? `${overview.pending_rebooking_requests} pending recovery case(s)`
              : 'Tracking recovery'}
          </div>
        </div>
      </div>

      {/* Primary Today's Flights Table */}
      <div className="card">
        <div className="ops-header" style={{ marginBottom: '14px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Plane size={19} color="var(--navy-900)" />
            <div>
              <h2 className="ops-section-title">
                {origin || destination || date
                  ? `Flights${origin || destination ? ` for ${origin || 'All'} → ${destination || 'All'}` : ''}${date ? ` (${date})` : ''}`
                  : scheduleScope === 'oag'
                    ? 'Live OAG Flight Schedule (Cached)'
                    : scheduleScope === 'today'
                      ? "Today's Scheduled Flights"
                      : 'Scheduled Airline Flights'}
              </h2>
              <div className="ops-muted">
                {displayedFlights.length} flight(s) shown • {oagFlights.length} synced from OAG Live Feed
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
            <button
              className={`btn btn-sm ${scheduleScope === 'all' ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setScheduleScope('all')}
            >
              All ({flights.length})
            </button>
            <button
              className={`btn btn-sm ${scheduleScope === 'oag' ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setScheduleScope('oag')}
            >
              OAG Live ({oagFlights.length})
            </button>
            <button
              className={`btn btn-sm ${scheduleScope === 'today' ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setScheduleScope('today')}
            >
              Today ({todaysFlights.length})
            </button>
          </div>
        </div>

        <StaffFlightSearchBar
          airports={airports}
          origin={origin}
          destination={destination}
          date={date}
          loading={searching}
          onOriginChange={setOrigin}
          onDestinationChange={setDestination}
          onDateChange={setDate}
          onSearch={(overrides) => void handleFetchRouteFlights(overrides)}
          onReset={() => void handleResetFilters()}
        />

        {loading ? (
          <div style={{ padding: '28px', textAlign: 'center', color: 'var(--slate-500)' }}>
            Loading scheduled flights...
          </div>
        ) : displayedFlights.length === 0 ? (
          <div style={{ padding: '32px', textAlign: 'center', color: 'var(--slate-500)' }}>
            {origin || destination || date ? (
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '10px' }}>
                <div>
                  No {overview?.airline_name ?? 'airline'} flights found for{' '}
                  <strong>
                    {origin || 'All'} → {destination || 'All'}
                  </strong>
                  {date ? ` on ${date}` : ''}. Verify airport codes (e.g. TRV → DEL) or clear filters.
                </div>
                <button className="btn btn-sm btn-outline" onClick={() => void handleResetFilters()}>
                  Show All Airline Flights
                </button>
              </div>
            ) : (
              'No flights scheduled yet. Create a flight from Flight Management.'
            )}
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Flight</th>
                  <th>Route</th>
                  <th>Departure</th>
                  <th>Arrival</th>
                  <th>Gate / Terminal</th>
                  <th>Booked / Open Seats</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {displayedFlights.map((f) => (
                  <tr key={f.id}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <strong>{f.flight_number}</strong>
                        <span
                          className={`badge ${f.is_live_external || f.data_source?.startsWith('OAG') ? 'badge-sky' : 'badge-slate'}`}
                          style={{ fontSize: '10px', padding: '2px 7px' }}
                        >
                          {f.is_live_external || f.data_source?.startsWith('OAG') ? 'OAG LIVE' : 'DEMO'}
                        </span>
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {f.aircraft_type}
                      </div>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>
                        {f.origin_code} → {f.destination_code}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {f.origin_city} to {f.destination_city}
                      </div>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{formatTime(f.estimated_departure)}</div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {f.delay_minutes > 0
                          ? `Sched ${formatTime(f.scheduled_departure)} (+${f.delay_minutes}m)`
                          : formatDateTime(f.scheduled_departure)}
                      </div>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{formatTime(f.estimated_arrival)}</div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {formatDateTime(f.estimated_arrival)}
                      </div>
                    </td>
                    <td>
                      <strong>{f.terminal}</strong> • Gate {f.gate}
                    </td>
                    <td>
                      <strong>{f.booked_passengers ?? 0}</strong> booked •{' '}
                      <span style={{ color: 'var(--slate-500)' }}>
                        {f.available_seats}/{f.total_seats} open
                      </span>
                    </td>
                    <td>
                      <StatusBadge status={f.status} />
                      {f.delay_minutes > 0 && f.status === 'DELAYED' && (
                        <div style={{ fontSize: '11px', color: 'var(--amber-600)', marginTop: '3px' }}>
                          +{f.delay_minutes} min
                        </div>
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        <button className="btn btn-sm btn-primary" onClick={() => openManage(f)}>
                          <SlidersHorizontal size={13} /> Manage
                        </button>
                        <button
                          className="btn btn-sm btn-outline"
                          onClick={() => navigate(`/ops/passengers?flight=${encodeURIComponent(f.flight_number)}`)}
                        >
                          Passengers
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

      {/* Quick Manage Flight Modal */}
      {managing && (
        <div className="ops-modal-backdrop" onClick={() => setManaging(null)}>
          <div className="ops-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ops-header" style={{ marginBottom: '16px' }}>
              <div>
                <h3 className="ops-section-title">
                  Manage {managing.flight_number} ({managing.origin_code} → {managing.destination_code})
                </h3>
                <div className="ops-muted">
                  Scheduled: {formatDateTime(managing.scheduled_departure)} • Booked:{' '}
                  {managing.booked_passengers ?? 0} passenger(s)
                </div>
              </div>
              <button className="btn btn-sm btn-outline" onClick={() => setManaging(null)}>
                <X size={15} />
              </button>
            </div>

            <form onSubmit={handleQuickSave} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <div>
                <label className="label">Operational Status</label>
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                  {(['ON_TIME', 'BOARDING', 'DEPARTED', 'DELAYED', 'CANCELLED'] as const).map(
                    (st) => (
                      <button
                        type="button"
                        key={st}
                        className={`btn btn-sm ${
                          nextStatus === st
                            ? st === 'CANCELLED'
                              ? 'btn-danger'
                              : st === 'DELAYED'
                                ? 'btn-amber'
                                : st === 'ON_TIME'
                                  ? 'btn-success'
                                  : 'btn-primary'
                            : 'btn-outline'
                        }`}
                        onClick={() => setNextStatus(st)}
                      >
                        {st.replaceAll('_', ' ')}
                      </button>
                    )
                  )}
                </div>
              </div>

              {nextStatus === 'DELAYED' && (
                <>
                  <div className="grid grid-2">
                    <div>
                      <label className="label">Delay Duration (minutes)</label>
                      <input
                        className="input"
                        type="number"
                        min={15}
                        max={1440}
                        value={delayMinutes}
                        onChange={(e) => applyDelayOffset(Number(e.target.value) || 0)}
                        required
                      />
                    </div>
                    <div>
                      <label className="label">Quick Presets</label>
                      <div style={{ display: 'flex', gap: '6px' }}>
                        {[60, 120, 180, 240].map((m) => (
                          <button
                            type="button"
                            key={m}
                            className="btn btn-sm btn-outline"
                            onClick={() => applyDelayOffset(m)}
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
                        value={estDep}
                        onChange={(e) => setEstDep(e.target.value)}
                      />
                    </div>
                    <div>
                      <label className="label">Revised Arrival Time</label>
                      <input
                        className="input"
                        type="datetime-local"
                        value={estArr}
                        onChange={(e) => setEstArr(e.target.value)}
                      />
                    </div>
                  </div>
                </>
              )}

              {(nextStatus === 'DELAYED' || nextStatus === 'CANCELLED') && (
                <div>
                  <label className="label">Operational Reason (Shown to Passengers)</label>
                  <input
                    className="input"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="e.g., Late inbound aircraft rotation / ATC flow delay"
                  />
                  <div
                    className="alert-banner alert-amber"
                    style={{ marginTop: '10px', marginBottom: 0, fontSize: '12px' }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <AlertTriangle size={15} />
                      Saving {nextStatus} immediately notifies all booked passengers and generates
                      recovery options without auto-rebooking.
                    </div>
                  </div>
                </div>
              )}

              {nextStatus === 'ON_TIME' && managing.status !== 'ON_TIME' && (
                <div className="alert-banner alert-sky" style={{ marginBottom: 0, fontSize: '12px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <CheckCircle size={15} />
                    Restores scheduled departure/arrival times and notifies un-rebooked passengers.
                  </div>
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '6px' }}>
                <button type="button" className="btn btn-outline" onClick={() => setManaging(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  <Clock size={14} /> {saving ? 'Updating...' : `Save as ${nextStatus.replaceAll('_', ' ')}`}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  CheckCircle,
  Luggage,
  RefreshCw,
  Search,
  Ticket,
  Users,
  X,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import type { Flight, RecoveryOffer, StaffAffectedPassenger } from '../../types';

const RECOVERY_STAGES = [
  'Affected',
  'Notified',
  'Recovery Options Available',
  'Offer Accepted',
  'Rebooking Pending',
  'Rebooked',
  'Refund Requested',
  'Assistance Requested',
  'On Schedule',
];

export const OpsPassengersPage: React.FC<{
  refreshKey: number;
  onMutated?: () => void;
}> = ({ refreshKey, onMutated }) => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [rows, setRows] = useState<StaffAffectedPassenger[]>([]);
  const [flights, setFlights] = useState<Flight[]>([]);
  const [offers, setOffers] = useState<RecoveryOffer[]>([]);
  const [query, setQuery] = useState('');
  const [selectedFlight, setSelectedFlight] = useState(searchParams.get('flight') || '');
  const [recoveryFilter, setRecoveryFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [inspectRow, setInspectRow] = useState<StaffAffectedPassenger | null>(null);
  const [voucherType, setVoucherType] = useState<'MEAL' | 'HOTEL' | 'LOUNGE'>('MEAL');
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = async () => {
    try {
      setError(null);
      const [bookingsList, flightsList, recoveryList] = await Promise.all([
        api.opsBookings({
          q: query || undefined,
          flight_number: selectedFlight || undefined,
        }),
        api.opsFlights(),
        api.opsRecovery(),
      ]);
      setRows(bookingsList);
      setFlights(flightsList);
      setOffers(recoveryList);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load passenger & recovery records.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, selectedFlight]);

  const handleFlightChange = (fn: string) => {
    setSelectedFlight(fn);
    if (fn) {
      setSearchParams({ flight: fn });
    } else {
      setSearchParams({});
    }
  };

  const filteredRows = useMemo(() => {
    if (!recoveryFilter) return rows;
    return rows.filter(
      (r) => (r.recovery_stage_label || r.recovery_status) === recoveryFilter
    );
  }, [rows, recoveryFilter]);

  const stats = useMemo(() => {
    const affected = rows.filter(
      (r) => r.flight_status === 'DELAYED' || r.flight_status === 'CANCELLED' || r.booking_status === 'DISRUPTED'
    ).length;
    const optionsReady = rows.filter(
      (r) => r.pending_offers_count > 0 || r.recovery_stage_label === 'Recovery Options Available'
    ).length;
    const rebooked = rows.filter(
      (r) => r.rebooking_status === 'REBOOKED' || r.recovery_stage_label === 'Rebooked'
    ).length;
    return { total: rows.length, affected, optionsReady, rebooked };
  }, [rows]);

  const handleIssueVoucher = async (row: StaffAffectedPassenger) => {
    setBusyId(row.booking_id);
    setFeedback(null);
    setError(null);
    try {
      const v = await api.opsIssueVoucher(
        row.booking_id,
        voucherType,
        `Disruption recovery ${voucherType} issued by Operations`
      );
      setFeedback(`Issued ${v.voucher_type} voucher ${v.voucher_code} for PNR ${row.pnr}.`);
      await load();
      onMutated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to issue voucher.');
    } finally {
      setBusyId(null);
    }
  };

  const handleCheckin = async (row: StaffAffectedPassenger) => {
    setBusyId(row.booking_id);
    setFeedback(null);
    setError(null);
    try {
      await api.opsUpdateBooking(row.booking_id, { checkin_status: 'CHECKED_IN' });
      setFeedback(`Checked in PNR ${row.pnr} (${row.passenger_name}).`);
      await load();
      onMutated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update check-in status.');
    } finally {
      setBusyId(null);
    }
  };

  const inspectedOffers = useMemo(() => {
    if (!inspectRow) return [];
    return offers.filter((o) => o.booking_id === inspectRow.booking_id);
  }, [inspectRow, offers]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="ops-header">
        <div>
          <h1 style={{ margin: '0 0 4px', fontSize: '22px', color: 'var(--navy-900)' }}>
            Passengers &amp; Recovery
          </h1>
          <div className="ops-muted">
            Track affected passengers by flight, recovery offers, alternative flights, and live
            passenger rebooking decisions
          </div>
        </div>
        <button className="btn btn-outline" onClick={() => void load()}>
          <RefreshCw size={15} /> Refresh Live State
        </button>
      </div>

      {/* Compact Summary Cards */}
      <div className="grid grid-4">
        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Bookings Shown</div>
          <div className="ops-kpi-value">{stats.total}</div>
          <div className="ops-kpi-sub">
            {selectedFlight ? `Filtered to ${selectedFlight}` : 'All airline flights'}
          </div>
        </div>
        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Affected Passengers</div>
          <div
            className="ops-kpi-value"
            style={{ color: stats.affected > 0 ? 'var(--amber-600)' : 'var(--navy-900)' }}
          >
            {stats.affected}
          </div>
          <div className="ops-kpi-sub">Delayed or cancelled flight bookings</div>
        </div>
        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Recovery Options Ready</div>
          <div className="ops-kpi-value" style={{ color: 'var(--sky-600)' }}>
            {stats.optionsReady}
          </div>
          <div className="ops-kpi-sub">Awaiting passenger selection</div>
        </div>
        <div className="ops-kpi-card">
          <div className="ops-kpi-label">Rebooked</div>
          <div className="ops-kpi-value" style={{ color: 'var(--emerald-600)' }}>
            {stats.rebooked}
          </div>
          <div className="ops-kpi-sub">Confirmed on alternative flights</div>
        </div>
      </div>

      {feedback && <div className="alert-banner alert-sky">{feedback}</div>}
      {error && <div className="alert-banner alert-red">{error}</div>}

      <div className="card">
        <div className="grid grid-3" style={{ marginBottom: '16px' }}>
          <div>
            <label className="label">Select Flight</label>
            <select
              className="select"
              value={selectedFlight}
              onChange={(e) => handleFlightChange(e.target.value)}
            >
              <option value="">All Airline Flights</option>
              {flights.map((f) => (
                <option key={f.id} value={f.flight_number}>
                  {f.flight_number} ({f.origin_code} → {f.destination_code}) — {f.status}
                  {f.delay_minutes > 0 ? ` (+${f.delay_minutes}m)` : ''}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Recovery State Filter</label>
            <select
              className="select"
              value={recoveryFilter}
              onChange={(e) => setRecoveryFilter(e.target.value)}
            >
              <option value="">All Recovery States</option>
              {RECOVERY_STAGES.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Search Passenger / PNR / Tag</label>
            <div style={{ display: 'flex', gap: '8px' }}>
              <input
                className="input"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void load();
                }}
                placeholder="Name, PNR, email, bag tag..."
              />
              <button className="btn btn-outline" onClick={() => void load()}>
                <Search size={14} />
              </button>
            </div>
          </div>
        </div>

        {loading ? (
          <div style={{ padding: '28px', textAlign: 'center', color: 'var(--slate-500)' }}>
            Loading passengers &amp; recovery status...
          </div>
        ) : filteredRows.length === 0 ? (
          <div style={{ padding: '32px', textAlign: 'center', color: 'var(--slate-500)' }}>
            <Users size={24} style={{ marginBottom: '8px', opacity: 0.5 }} />
            <div>No passenger bookings match your filter.</div>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Passenger</th>
                  <th>PNR / Seat</th>
                  <th>Original Flight</th>
                  <th>Disruption Status</th>
                  <th>Recovery Status</th>
                  <th>Selected Recovery / Alt Flight</th>
                  <th>Rebooking Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredRows.map((r) => (
                  <tr key={r.booking_id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{r.passenger_name}</div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {r.passenger_email}
                      </div>
                    </td>
                    <td>
                      <div className="mono" style={{ fontWeight: 700 }}>
                        {r.pnr}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        Seat {r.seat_number} •{' '}
                        <Link
                          to={`/ops/baggage?q=${encodeURIComponent(r.baggage_tag)}`}
                          style={{ color: 'var(--sky-600)', textDecoration: 'none' }}
                        >
                          {r.baggage_tag}
                        </Link>
                      </div>
                    </td>
                    <td>
                      <strong>{r.original_flight || r.original_or_active_flight}</strong>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {r.origin_code} → {r.destination_code}
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={r.flight_status} />
                      {r.delay_minutes > 0 && (
                        <div style={{ fontSize: '11px', color: 'var(--amber-600)', marginTop: '3px' }}>
                          +{r.delay_minutes} min
                        </div>
                      )}
                    </td>
                    <td>
                      <StatusBadge status={r.recovery_stage_label || r.recovery_status} />
                    </td>
                    <td>
                      <div style={{ fontWeight: 600, fontSize: '13px' }}>
                        {r.alternative_flight ? `→ ${r.alternative_flight}` : '—'}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                        {r.selected_recovery_option || 'None Required'}
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={r.rebooking_status || r.booking_status} />
                      {r.voucher_count > 0 && (
                        <div style={{ fontSize: '11px', color: 'var(--emerald-600)', marginTop: '3px' }}>
                          {r.voucher_count} voucher(s)
                        </div>
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        <button
                          className="btn btn-sm btn-outline"
                          onClick={() => setInspectRow(r)}
                        >
                          Details
                        </button>
                        {r.checkin_status !== 'CHECKED_IN' && r.flight_status !== 'CANCELLED' && (
                          <button
                            className="btn btn-sm btn-outline"
                            disabled={busyId === r.booking_id}
                            onClick={() => void handleCheckin(r)}
                          >
                            <CheckCircle size={13} /> Check In
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Passenger Recovery & Assistance Inspector Modal */}
      {inspectRow && (
        <div className="ops-modal-backdrop" onClick={() => setInspectRow(null)}>
          <div className="ops-modal ops-modal-lg" onClick={(e) => e.stopPropagation()}>
            <div className="ops-header" style={{ marginBottom: '16px' }}>
              <div>
                <h3 className="ops-section-title">
                  {inspectRow.passenger_name} • PNR {inspectRow.pnr}
                </h3>
                <div className="ops-muted">
                  Flight {inspectRow.original_or_active_flight} ({inspectRow.origin_code} →{' '}
                  {inspectRow.destination_code}) • Baggage{' '}
                  <span className="mono">{inspectRow.baggage_tag}</span>
                </div>
              </div>
              <button className="btn btn-sm btn-outline" onClick={() => setInspectRow(null)}>
                <X size={15} />
              </button>
            </div>

            <div className="grid grid-3" style={{ marginBottom: '16px' }}>
              <div className="card" style={{ padding: '12px 14px' }}>
                <div className="ops-kpi-label">Disruption Status</div>
                <div style={{ marginTop: '6px' }}>
                  <StatusBadge status={inspectRow.flight_status} />
                </div>
              </div>
              <div className="card" style={{ padding: '12px 14px' }}>
                <div className="ops-kpi-label">Recovery Stage</div>
                <div style={{ marginTop: '6px' }}>
                  <StatusBadge
                    status={inspectRow.recovery_stage_label || inspectRow.recovery_status}
                  />
                </div>
              </div>
              <div className="card" style={{ padding: '12px 14px' }}>
                <div className="ops-kpi-label">Rebooking Status</div>
                <div style={{ marginTop: '6px' }}>
                  <StatusBadge
                    status={inspectRow.rebooking_status || inspectRow.booking_status}
                  />
                </div>
              </div>
            </div>

            {/* Assistance Voucher Issuance (if eligible) */}
            <div
              className="card"
              style={{ marginBottom: '16px', background: 'var(--slate-50)', padding: '14px 16px' }}
            >
              <div className="ops-header">
                <div>
                  <div style={{ fontWeight: 600, fontSize: '14px' }}>
                    Passenger Assistance Vouchers ({inspectRow.voucher_count} issued)
                  </div>
                  <div className="ops-muted">
                    {inspectRow.voucher_eligible
                      ? 'Eligible for disruption assistance based on delay/cancellation status.'
                      : 'Flight currently does not trigger disruption voucher rules.'}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                  <select
                    className="select"
                    style={{ width: '130px', padding: '7px 10px' }}
                    value={voucherType}
                    onChange={(e) =>
                      setVoucherType(e.target.value as 'MEAL' | 'HOTEL' | 'LOUNGE')
                    }
                  >
                    <option value="MEAL">MEAL</option>
                    <option value="HOTEL">HOTEL</option>
                    <option value="LOUNGE">LOUNGE</option>
                  </select>
                  <button
                    className="btn btn-sm btn-primary"
                    disabled={!inspectRow.voucher_eligible || busyId === inspectRow.booking_id}
                    onClick={() => void handleIssueVoucher(inspectRow)}
                  >
                    <Ticket size={14} /> Issue Voucher
                  </button>
                </div>
              </div>
            </div>

            {/* Recovery Offers List */}
            <div>
              <h4 style={{ margin: '0 0 10px', fontSize: '14px', color: 'var(--navy-900)' }}>
                Generated Recovery Options ({inspectedOffers.length})
              </h4>
              {inspectedOffers.length === 0 ? (
                <div className="ops-muted" style={{ paddingBottom: '10px' }}>
                  No recovery offers generated for this booking yet.
                </div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Strategy</th>
                        <th>Alternative Flight</th>
                        <th>Seats Open</th>
                        <th>Status</th>
                        <th>Details</th>
                      </tr>
                    </thead>
                    <tbody>
                      {inspectedOffers.map((o) => (
                        <tr key={o.id}>
                          <td>
                            <strong>{o.strategy}</strong>
                          </td>
                          <td>
                            <strong>{o.target_flight_number}</strong> ({o.target_airline_code})
                          </td>
                          <td>{o.seats_available}</td>
                          <td>
                            <StatusBadge status={o.status} />
                          </td>
                          <td style={{ fontSize: '12px', color: 'var(--slate-700)' }}>
                            {o.recommendation_reason}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '16px' }}>
              <Link
                to={`/ops/baggage?q=${encodeURIComponent(inspectRow.baggage_tag)}`}
                className="btn btn-sm btn-outline"
              >
                <Luggage size={14} /> Track / Update Baggage ({inspectRow.baggage_tag})
              </Link>
              <button className="btn btn-sm btn-outline" onClick={() => setInspectRow(null)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

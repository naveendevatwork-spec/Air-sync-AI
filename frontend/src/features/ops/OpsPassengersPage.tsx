import React, { useEffect, useState } from 'react';
import { Search, Users } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import type { StaffAffectedPassenger } from '../../types';

export const OpsPassengersPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [rows, setRows] = useState<StaffAffectedPassenger[]>([]);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      setError(null);
      setRows(
        await api.opsBookings({
          q: query || undefined,
          status: statusFilter || undefined,
        })
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load airline bookings.');
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, statusFilter]);

  const updateBookingState = async (
    bookingId: string,
    payload: { checkin_status?: 'CHECKED_IN' | 'NOT_CHECKED_IN'; boarding_status?: 'BOARDED' | 'NOT_BOARDED' }
  ) => {
    setFeedback(null);
    setError(null);
    try {
      const res = await api.opsUpdateBooking(bookingId, payload);
      setFeedback(`Updated booking ${res.pnr} successfully.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update booking.');
    }
  };

  return (
    <div className="card">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px',
          marginBottom: '16px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Users size={20} color="var(--navy-900)" />
          <div>
            <h2 style={{ margin: 0, fontSize: '20px' }}>Passenger & Booking Management</h2>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              Tenant-isolated bookings, check-in/boarding control & recovery eligibility
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-3" style={{ marginBottom: '14px' }}>
        <div>
          <label className="label">Search PNR / Passenger / Flight / Baggage</label>
          <div style={{ display: 'flex', gap: '8px' }}>
            <input
              className="input"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search PNR, name, email, flight..."
            />
            <button className="btn btn-outline" onClick={() => void load()}>
              <Search size={14} /> Search
            </button>
          </div>
        </div>
        <div>
          <label className="label">Booking Status</label>
          <select
            className="select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="CONFIRMED">CONFIRMED</option>
            <option value="DISRUPTED">DISRUPTED</option>
            <option value="REBOOKED">REBOOKED</option>
          </select>
        </div>
      </div>

      {feedback && <div className="alert-banner alert-sky">{feedback}</div>}
      {error && <div className="alert-banner alert-red">{error}</div>}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>PNR</th>
              <th>Passenger & Contact</th>
              <th>Flight & Route</th>
              <th>Booking / Check-In / Board</th>
              <th>Seat & Baggage</th>
              <th>Recovery & Vouchers</th>
              <th>Staff Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.booking_id}>
                <td className="mono">
                  <strong>{r.pnr}</strong>
                </td>
                <td>
                  <div style={{ fontWeight: 600 }}>{r.passenger_name}</div>
                  <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                    {r.passenger_email} • {r.passenger_phone || 'N/A'}
                  </div>
                </td>
                <td>
                  <strong>{r.original_or_active_flight}</strong> ({r.origin_code} → {r.destination_code})
                  <div style={{ marginTop: '4px' }}>
                    <StatusBadge status={r.flight_status} />
                  </div>
                </td>
                <td>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                    <StatusBadge status={r.booking_status} />
                    <span style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                      Check-in: {r.checkin_status} • Board: {r.boarding_status}
                    </span>
                  </div>
                </td>
                <td>
                  <div>Seat <strong>{r.seat_number}</strong></div>
                  <div className="mono" style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                    {r.baggage_tag}
                  </div>
                </td>
                <td>
                  <div style={{ fontSize: '12px' }}>
                    Recovery: <strong>{r.recovery_status}</strong> ({r.pending_offers_count} pending offers)
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                    {r.voucher_count} vouchers ({r.voucher_eligible ? 'Eligible' : 'No'}) • {r.rebooking_count} rebooks
                  </div>
                </td>
                <td>
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    {r.checkin_status !== 'CHECKED_IN' && (
                      <button
                        className="btn btn-outline"
                        style={{ padding: '5px 8px', fontSize: '12px' }}
                        onClick={() =>
                          void updateBookingState(r.booking_id, { checkin_status: 'CHECKED_IN' })
                        }
                      >
                        Check In
                      </button>
                    )}
                    {r.boarding_status !== 'BOARDED' && (
                      <button
                        className="btn btn-primary"
                        style={{ padding: '5px 8px', fontSize: '12px' }}
                        onClick={() =>
                          void updateBookingState(r.booking_id, { boarding_status: 'BOARDED' })
                        }
                      >
                        Mark Boarded
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={7} style={{ textAlign: 'center', color: 'var(--slate-500)', padding: '20px' }}>
                  No passenger bookings found for your airline matching this filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};

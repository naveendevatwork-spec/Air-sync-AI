import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Briefcase, CheckCircle, Plane, Plus, Sparkles } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime, formatTime } from '../../utils/format';
import type { BookingDetail } from '../../types';

interface Props {
  bookings: BookingDetail[];
  loading: boolean;
  onUpdated: () => Promise<void>;
}

export const MyTripsPage: React.FC<Props> = ({ bookings, loading, onUpdated }) => {
  const [filter, setFilter] = useState<'upcoming' | 'active' | 'past' | 'all'>('upcoming');
  const [busyId, setBusyId] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const categorized = useMemo(() => {
    const active = bookings.filter(
      (b) =>
        b.active_flight.status === 'BOARDING' ||
        b.active_flight.status === 'DEPARTED' ||
        b.active_flight.status === 'DELAYED' ||
        b.active_flight.status === 'CANCELLED' ||
        b.booking_status === 'DISRUPTED'
    );
    const past = bookings.filter(
      (b) =>
        b.active_flight.status === 'LANDED' ||
        b.booking_status === 'CANCELLED'
    );
    const upcoming = bookings.filter(
      (b) => b.active_flight.status !== 'LANDED' && b.booking_status !== 'CANCELLED'
    );
    return { upcoming, active, past, all: bookings };
  }, [bookings]);

  const visible = categorized[filter];

  const handleCheckin = async (b: BookingDetail) => {
    setBusyId(b.id);
    setMsg(null);
    setErr(null);
    try {
      await api.checkinBooking(b.id);
      setMsg(`Online check-in completed for PNR ${b.pnr} (${b.active_flight.flight_number}).`);
      await onUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Check-in failed.');
    } finally {
      setBusyId(null);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'grid', gap: '14px' }}>
        <div className="pax-skeleton" style={{ height: '76px' }} />
        <div className="pax-skeleton" style={{ height: '160px' }} />
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div className="pax-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', marginBottom: '14px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Briefcase size={20} color="var(--pax-royal-600)" />
            <div>
              <h1 style={{ margin: 0, fontSize: '21px', fontWeight: 800 }}>My Trips</h1>
              <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>
                Manage bookings, live flight status, boarding passes, baggage & disruption recovery
              </div>
            </div>
          </div>
          <Link to="/passenger/book" className="btn pax-btn-royal" style={{ minHeight: '40px' }}>
            <Plus size={15} /> Book Flight
          </Link>
        </div>

        <div className="pax-seg-tabs">
          <button
            type="button"
            className={`pax-seg-btn ${filter === 'upcoming' ? 'active' : ''}`}
            onClick={() => setFilter('upcoming')}
          >
            Upcoming ({categorized.upcoming.length})
          </button>
          <button
            type="button"
            className={`pax-seg-btn ${filter === 'active' ? 'active' : ''}`}
            onClick={() => setFilter('active')}
          >
            Active / Disrupted ({categorized.active.length})
          </button>
          <button
            type="button"
            className={`pax-seg-btn ${filter === 'past' ? 'active' : ''}`}
            onClick={() => setFilter('past')}
          >
            Past ({categorized.past.length})
          </button>
          <button
            type="button"
            className={`pax-seg-btn ${filter === 'all' ? 'active' : ''}`}
            onClick={() => setFilter('all')}
          >
            All ({categorized.all.length})
          </button>
        </div>

        {msg && <div className="alert-banner alert-sky" style={{ marginTop: '12px', marginBottom: 0 }}>{msg}</div>}
        {err && <div className="alert-banner alert-red" style={{ marginTop: '12px', marginBottom: 0 }}>{err}</div>}
      </div>

      {visible.length === 0 ? (
        <div className="pax-card" style={{ textAlign: 'center', padding: '32px' }}>
          <h3 style={{ margin: '0 0 6px' }}>No trips in this category</h3>
          <p style={{ color: 'var(--pax-muted)', fontSize: '13px', marginBottom: '14px' }}>
            Book a simulated flight to view live schedules, boarding passes, and baggage timelines.
          </p>
          <Link to="/passenger/book" className="btn pax-btn-royal">
            Search & Book Flight
          </Link>
        </div>
      ) : (
        visible.map((b) => {
          const f = b.active_flight;
          const disrupted = f.status === 'DELAYED' || f.status === 'CANCELLED';
          const pendingOffers = b.recovery_offers.filter((o) => o.status === 'PENDING').length;

          return (
            <div
              key={b.id}
              className="pax-card pax-card-interactive"
              style={{
                borderLeft: disrupted ? '4px solid #d97706' : '4px solid var(--pax-royal-600)',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '14px' }}>
                <div style={{ flex: '1 1 320px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <span className="badge badge-sky">
                      {b.airline_name} ({b.airline_code})
                    </span>
                    <span className="mono" style={{ fontWeight: 700, fontSize: '13px' }}>
                      PNR {b.pnr}
                    </span>
                    <StatusBadge status={f.status} />
                    <StatusBadge status={b.booking_status} />
                  </div>

                  <div className="pax-route-line" style={{ marginTop: '12px', maxWidth: '420px' }}>
                    <div>
                      <div style={{ fontSize: '22px', fontWeight: 800 }}>{f.origin_code}</div>
                      <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>{formatTime(f.estimated_departure)}</div>
                    </div>
                    <div style={{ flex: 1, textAlign: 'center' }}>
                      <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--pax-royal-600)' }}>
                        {f.flight_number}
                      </div>
                      <div className="pax-route-track" style={{ margin: '4px 0' }} />
                      <div style={{ fontSize: '11px', color: 'var(--pax-muted)' }}>
                        {f.terminal} / Gate {f.gate}
                      </div>
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      <div style={{ fontSize: '22px', fontWeight: 800 }}>{f.destination_code}</div>
                      <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>{formatTime(f.estimated_arrival)}</div>
                    </div>
                  </div>

                  <div style={{ fontSize: '12px', color: 'var(--pax-muted)', marginTop: '10px', display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '6px' }}>
                    <span>
                      Seat <strong>{b.seat_number}</strong> ({b.cabin_class}) • Check-in:{' '}
                      <strong>{b.checkin_status}</strong> • Bag{' '}
                      <span className="mono">{b.baggage_tag}</span>:
                    </span>
                    <StatusBadge status={b.baggage_status || 'NOT_RECEIVED'} />
                    <span>• {formatDateTime(f.scheduled_departure)}</span>
                  </div>

                  {disrupted && (
                    <div style={{ fontSize: '12px', color: '#b45309', fontWeight: 600, marginTop: '8px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <AlertTriangle size={14} />
                      {f.disruption_reason || `Flight ${f.status}`}
                      {pendingOffers > 0 ? ` • ${pendingOffers} AI recovery option(s) ready` : ''}
                    </div>
                  )}
                </div>

                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                  {b.checkin_status !== 'CHECKED_IN' && f.status !== 'CANCELLED' && (
                    <button
                      className="btn btn-outline"
                      style={{ minHeight: '40px' }}
                      disabled={busyId === b.id}
                      onClick={() => void handleCheckin(b)}
                    >
                      <CheckCircle size={15} /> Check In
                    </button>
                  )}
                  <Link
                    to={`/passenger/trips/${b.id}`}
                    className="btn pax-btn-royal"
                    style={{ minHeight: '40px' }}
                  >
                    <Plane size={15} /> View Trip Details
                  </Link>
                  {disrupted && (
                    <Link
                      to={`/passenger/trips/${b.id}?tab=recovery`}
                      className="btn pax-btn-violet"
                      style={{ minHeight: '40px' }}
                    >
                      <Sparkles size={15} /> Recovery Options
                    </Link>
                  )}
                </div>
              </div>
            </div>
          );
        })
      )}
    </div>
  );
};

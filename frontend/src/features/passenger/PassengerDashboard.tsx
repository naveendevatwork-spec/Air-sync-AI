import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Bot,
  Luggage,
  Plane,
  PlusCircle,
  QrCode,
  RefreshCw,
  Ticket,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime, formatTime } from '../../utils/format';
import type { BaggageRecord, BookingDetail, Flight, UserSummary } from '../../types';

interface Props {
  user: UserSummary;
  booking: BookingDetail | null;
  baggage: BaggageRecord | null;
  loading: boolean;
  onBookingCreated: () => Promise<void>;
}

export const PassengerDashboard: React.FC<Props> = ({
  user,
  booking,
  baggage,
  loading,
  onBookingCreated,
}) => {
  const [flights, setFlights] = useState<Flight[]>([]);
  const [selectedFlight, setSelectedFlight] = useState('AI204');
  const [connectingFlight, setConnectingFlight] = useState('AI405');
  const [checkInBag, setCheckInBag] = useState(true);
  const [creating, setCreating] = useState(false);
  const [createErr, setCreateErr] = useState<string | null>(null);

  useEffect(() => {
    if (!booking) {
      void api
        .getFlights()
        .then((list) => {
          setFlights(list);
          if (list.length > 0 && !list.some((f) => f.flight_number === selectedFlight)) {
            setSelectedFlight(list[0].flight_number);
          }
        })
        .catch(() => {});
    }
  }, [booking]);

  const handleBook = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setCreateErr(null);
    try {
      await api.createBooking({
        flight_ref: selectedFlight,
        connecting_flight_ref: connectingFlight || undefined,
        check_in_baggage: checkInBag,
      });
      await onBookingCreated();
    } catch (err) {
      setCreateErr(err instanceof Error ? err.message : 'Unable to create booking');
    } finally {
      setCreating(false);
    }
  };

  if (loading) {
    return <div className="card">Loading your flight recovery workspace...</div>;
  }

  if (!booking) {
    return (
      <div className="card" style={{ maxWidth: '720px' }}>
        <h2 style={{ margin: '0 0 6px' }}>Welcome, {user.full_name}</h2>
        <p style={{ color: 'var(--slate-500)', marginTop: 0 }}>
          No active PNR booking is linked to your account yet. Select a flight below to create a
          test booking (persisted in Supabase PostgreSQL with checked baggage in MongoDB Atlas).
        </p>

        <form onSubmit={handleBook} className="grid grid-2" style={{ marginTop: '16px' }}>
          <div>
            <label className="label">Flight</label>
            <select
              className="select"
              value={selectedFlight}
              onChange={(e) => setSelectedFlight(e.target.value)}
            >
              {flights
                .filter((f) => f.status !== 'CANCELLED' && f.available_seats > 0)
                .map((f) => (
                  <option key={f.id} value={f.flight_number}>
                    {f.flight_number} ({f.origin_code} → {f.destination_code}) • {f.status} •{' '}
                    {f.available_seats} seats
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label className="label">Optional Onward Connection</label>
            <select
              className="select"
              value={connectingFlight}
              onChange={(e) => setConnectingFlight(e.target.value)}
            >
              <option value="">None (Direct trip only)</option>
              {flights
                .filter((f) => f.flight_number !== selectedFlight)
                .map((f) => (
                  <option key={f.id} value={f.flight_number}>
                    {f.flight_number} ({f.origin_code} → {f.destination_code})
                  </option>
                ))}
            </select>
          </div>

          <div style={{ gridColumn: '1 / -1', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <input
              id="checkInBag"
              type="checkbox"
              checked={checkInBag}
              onChange={(e) => setCheckInBag(e.target.checked)}
            />
            <label htmlFor="checkInBag" style={{ fontSize: '14px' }}>
              Check in baggage (creates initial MongoDB Atlas scan events)
            </label>
          </div>

          {createErr && (
            <div className="alert-banner alert-red" style={{ gridColumn: '1 / -1', marginBottom: 0 }}>
              {createErr}
            </div>
          )}

          <div style={{ gridColumn: '1 / -1' }}>
            <button className="btn btn-primary" type="submit" disabled={creating}>
              <PlusCircle size={16} />
              {creating ? 'Creating Booking...' : 'Create Flight Booking'}
            </button>
          </div>
        </form>
      </div>
    );
  }

  const f = booking.active_flight;
  const isDisrupted = f.status === 'DELAYED' || f.status === 'CANCELLED';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {isDisrupted && (
        <div className={`alert-banner ${f.status === 'CANCELLED' ? 'alert-red' : 'alert-amber'}`}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <AlertTriangle size={22} />
            <div>
              <div style={{ fontWeight: 700 }}>
                Disruption Alert: Flight {f.flight_number} is {f.status}
                {f.delay_minutes > 0 ? ` (+${f.delay_minutes} minutes)` : ''}
              </div>
              <div style={{ fontSize: '13px', opacity: 0.9 }}>
                {f.disruption_reason || 'Airline Operations issued an operational schedule update.'}
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            <Link to="/passenger/recovery" className="btn btn-primary">
              <RefreshCw size={15} />
              Compare Recovery Options
            </Link>
            <Link to="/passenger/assistant" className="btn btn-sky">
              <Bot size={15} />
              Ask AI Assistant
            </Link>
          </div>
        </div>
      )}

      <div className="card-navy">
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            flexWrap: 'wrap',
            gap: '14px',
          }}
        >
          <div>
            <div style={{ fontSize: '13px', opacity: 0.78 }}>
              Welcome back, {user.full_name}
            </div>
            <h2 style={{ margin: '6px 0 4px', fontSize: '24px' }}>
              {booking.airline_name} ({booking.airline_code}) • {f.origin_code} → {f.destination_code} • Flight{' '}
              {f.flight_number}
            </h2>
            <div style={{ fontSize: '13px', opacity: 0.85 }}>
              PNR <span className="mono">{booking.pnr}</span> • Seat{' '}
              <strong>{booking.seat_number}</strong> • Terminal {f.terminal}, Gate {f.gate} •{' '}
              Check-in: <strong>{booking.checkin_status}</strong> • Boarding:{' '}
              <strong>{f.boarding_status || booking.boarding_status}</strong>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <StatusBadge status={f.status} />
            <StatusBadge status={booking.booking_status} />
          </div>
        </div>

        <div
          className="grid grid-4"
          style={{
            marginTop: '20px',
            paddingTop: '16px',
            borderTop: '1px solid rgba(255,255,255,0.14)',
          }}
        >
          <div>
            <div style={{ fontSize: '11px', opacity: 0.7 }}>SCHEDULED DEPARTURE</div>
            <div style={{ fontSize: '18px', fontWeight: 700 }}>{formatTime(f.scheduled_departure)}</div>
            <div style={{ fontSize: '12px', opacity: 0.75 }}>{formatDateTime(f.scheduled_departure)}</div>
          </div>
          <div>
            <div style={{ fontSize: '11px', opacity: 0.7 }}>UPDATED DEPARTURE</div>
            <div style={{ fontSize: '18px', fontWeight: 700 }}>
              {formatTime(f.estimated_departure)}
            </div>
            <div style={{ fontSize: '12px', opacity: 0.75 }}>
              {f.delay_minutes > 0 ? `+${f.delay_minutes} min delay` : 'On Schedule'}
            </div>
          </div>
          <div>
            <div style={{ fontSize: '11px', opacity: 0.7 }}>UPDATED ARRIVAL</div>
            <div style={{ fontSize: '18px', fontWeight: 700 }}>{formatTime(f.estimated_arrival)}</div>
            <div style={{ fontSize: '12px', opacity: 0.75 }}>{f.destination_city || f.destination_code}</div>
          </div>
          <div>
            <div style={{ fontSize: '11px', opacity: 0.7 }}>LEGACY LOCATOR</div>
            <div className="mono" style={{ fontSize: '16px', fontWeight: 600 }}>
              {booking.legacy_record_locator}
            </div>
            <div style={{ fontSize: '12px', opacity: 0.75 }}>{f.aircraft_type}</div>
          </div>
        </div>
      </div>

      {booking.connection_risk && (
        <div
          className={`alert-banner ${
            booking.connection_risk.risk_level === 'HIGH' ||
            booking.connection_risk.risk_level === 'CRITICAL'
              ? 'alert-red'
              : booking.connection_risk.risk_level === 'MEDIUM'
                ? 'alert-amber'
                : 'alert-sky'
          }`}
          style={{ marginBottom: 0 }}
        >
          <div>
            <strong>
              Onward Connection ({booking.connection_risk.connecting_flight_number} •{' '}
              {booking.connection_risk.connecting_route}):
            </strong>{' '}
            {booking.connection_risk.summary}
          </div>
          <StatusBadge status={booking.connection_risk.risk_level} />
        </div>
      )}

      <div className="grid grid-3">
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 style={{ margin: 0, fontSize: '16px' }}>Baggage Snapshot</h3>
            <Luggage size={18} color="var(--sky-600)" />
          </div>
          <p style={{ fontSize: '13px', color: 'var(--slate-500)', margin: '8px 0 12px' }}>
            Tag <span className="mono">{booking.baggage_tag}</span>
          </p>
          {baggage ? (
            <>
              <StatusBadge status={baggage.current_stage} />
              <div style={{ fontSize: '13px', marginTop: '10px', fontWeight: 500 }}>
                {baggage.current_location}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--slate-500)', marginTop: '4px' }}>
                Last scan: {formatDateTime(baggage.last_scan)}
              </div>
            </>
          ) : (
            <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>No baggage scans yet.</div>
          )}
          <div style={{ marginTop: '14px' }}>
            <Link to="/passenger/baggage" className="btn btn-outline" style={{ width: '100%' }}>
              Open Live Timeline
            </Link>
          </div>
        </div>

        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 style={{ margin: 0, fontSize: '16px' }}>Voucher Entitlements</h3>
            <Ticket size={18} color="var(--sky-600)" />
          </div>
          <p style={{ fontSize: '13px', color: 'var(--slate-500)', margin: '8px 0 12px' }}>
            {booking.voucher_eligibility.reason}
          </p>
          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginBottom: '12px' }}>
            {booking.voucher_eligibility.eligible ? (
              booking.voucher_eligibility.eligible_types.map((t) => (
                <span key={t} className="badge badge-green">
                  {t} ELIGIBLE
                </span>
              ))
            ) : (
              <span className="badge badge-slate">NOT TRIGGERED</span>
            )}
          </div>
          <div style={{ fontSize: '13px', marginBottom: '14px' }}>
            Issued vouchers: <strong>{booking.vouchers.length}</strong>
          </div>
          <Link to="/passenger/vouchers" className="btn btn-outline" style={{ width: '100%' }}>
            Open Voucher Wallet
          </Link>
        </div>

        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 style={{ margin: 0, fontSize: '16px' }}>Quick Recovery Actions</h3>
            <Plane size={18} color="var(--sky-600)" />
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginTop: '14px' }}>
            <Link to="/passenger/search" className="btn btn-primary">
              <PlusCircle size={15} />
              Search & Book Flights
            </Link>
            <Link to="/passenger/recovery" className="btn btn-outline">
              <RefreshCw size={15} />
              Disruption Recovery ({booking.recovery_offers?.filter((o) => o.status === 'PENDING').length || 0} Offers)
            </Link>
            <Link to="/passenger/boarding-pass" className="btn btn-outline">
              <QrCode size={15} />
              View Boarding Pass
            </Link>
            <Link to="/passenger/assistant" className="btn btn-sky">
              <Bot size={15} />
              Launch AI Recovery Agent
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
};

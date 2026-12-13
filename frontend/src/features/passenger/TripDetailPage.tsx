import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle,
  Lock,
  Luggage,
  Plane,
  QrCode,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { BoardingPassPage } from './BoardingPassPage';
import { BaggageTrackerPage } from './BaggageTrackerPage';
import { DisruptionRecoveryPage } from './DisruptionRecoveryPage';
import { RebookingPage } from './RebookingPage';
import { VoucherWalletPage } from './VoucherWalletPage';
import { formatDateTime, formatTime } from '../../utils/format';
import type { BaggageRecord, BookingDetail } from '../../types';

type TabKey = 'overview' | 'boarding' | 'baggage' | 'recovery';

interface Props {
  bookings: BookingDetail[];
  refreshKey: number;
  onSelectBooking: (id: string) => void;
  onUpdated: () => Promise<void>;
}

export const TripDetailPage: React.FC<Props> = ({
  bookings,
  refreshKey,
  onSelectBooking,
  onUpdated,
}) => {
  const { bookingId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const initialTab = (searchParams.get('tab') as TabKey) || 'overview';
  const [tab, setTab] = useState<TabKey>(initialTab);
  const [baggage, setBaggage] = useState<BaggageRecord | null>(null);
  const [baggageErr, setBaggageErr] = useState<string | null>(null);
  const [checkingIn, setCheckingIn] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const booking = bookings.find((b) => b.id === bookingId) ?? bookings[0] ?? null;

  useEffect(() => {
    const t = searchParams.get('tab') as TabKey | null;
    if (t && ['overview', 'boarding', 'baggage', 'recovery'].includes(t)) {
      setTab(t);
    }
  }, [searchParams]);

  useEffect(() => {
    if (booking?.id) {
      onSelectBooking(booking.id);
    }
  }, [booking?.id]);

  useEffect(() => {
    if (!booking?.baggage_tag) {
      setBaggage(null);
      return;
    }
    api
      .getBaggage(booking.baggage_tag)
      .then((rec) => {
        setBaggage(rec);
        setBaggageErr(null);
      })
      .catch((err) => {
        setBaggage(null);
        setBaggageErr(
          err instanceof Error ? err.message : 'Unable to reach cloud baggage store.'
        );
      });
  }, [booking?.baggage_tag, refreshKey]);

  if (!booking) {
    return (
      <div className="pax-card">
        <h2>Trip Not Found</h2>
        <p style={{ color: 'var(--pax-muted)' }}>No matching trip was found for your account.</p>
        <Link to="/passenger/trips" className="btn pax-btn-royal">
          Back to My Trips
        </Link>
      </div>
    );
  }

  const f = booking.active_flight;
  const disrupted = f.status === 'DELAYED' || f.status === 'CANCELLED' || booking.booking_status === 'DISRUPTED';

  const switchTab = (next: TabKey) => {
    setTab(next);
    setSearchParams({ tab: next });
  };

  const handleCheckin = async () => {
    setCheckingIn(true);
    setMsg(null);
    try {
      await api.checkinBooking(booking.id);
      setMsg(`Online check-in completed for PNR ${booking.pnr}.`);
      await onUpdated();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Check-in failed.');
    } finally {
      setCheckingIn(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
        <button
          className="btn btn-outline"
          style={{ minHeight: '38px' }}
          onClick={() => navigate('/passenger/trips')}
        >
          <ArrowLeft size={15} /> All Trips
        </button>
        <Link
          to="/passenger/assist"
          className="btn pax-btn-violet"
          style={{ minHeight: '38px' }}
          onClick={() => onSelectBooking(booking.id)}
        >
          <Sparkles size={15} /> Open AI Travel Assist for {booking.pnr}
        </Link>
      </div>

      {/* Trip Header Summary */}
      <div className="pax-hero" style={{ padding: '22px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <span className="badge badge-sky">
                {booking.airline_name} ({booking.airline_code})
              </span>
              <span className="mono" style={{ fontSize: '13px', fontWeight: 700, opacity: 0.9 }}>
                PNR {booking.pnr}
              </span>
              <StatusBadge status={f.status} />
              <StatusBadge status={booking.booking_status} />
            </div>
            <h1 style={{ margin: '10px 0 4px', fontSize: '24px', fontWeight: 800 }}>
              {f.origin_code} → {f.destination_code} • Flight {f.flight_number}
            </h1>
            <div style={{ fontSize: '13px', opacity: 0.85 }}>
              Seat <strong>{booking.seat_number}</strong> ({booking.cabin_class}) • Terminal{' '}
              {f.terminal} / Gate {f.gate} • Check-in: <strong>{booking.checkin_status}</strong>
            </div>
          </div>

          {booking.checkin_status !== 'CHECKED_IN' && f.status !== 'CANCELLED' && (
            <button className="btn pax-btn-royal" disabled={checkingIn} onClick={() => void handleCheckin()}>
              <CheckCircle size={15} /> {checkingIn ? 'Checking in...' : 'Online Check-In'}
            </button>
          )}
        </div>
      </div>

      {disrupted && (
        <div className={`alert-banner ${f.status === 'CANCELLED' ? 'alert-red' : 'alert-amber'}`} style={{ marginBottom: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <AlertTriangle size={20} />
            <div>
              <strong>Flight {f.status}:</strong>{' '}
              {f.disruption_reason || 'Airline operations posted an update.'}
              {f.delay_minutes > 0 ? ` (+${f.delay_minutes} min delay)` : ''}
            </div>
          </div>
          <button className="btn btn-primary" onClick={() => switchTab('recovery')}>
            View Recovery & Vouchers
          </button>
        </div>
      )}

      {msg && <div className="alert-banner alert-sky" style={{ marginBottom: 0 }}>{msg}</div>}

      {/* Sub-Navigation Tabs inside Trip Detail */}
      <div className="pax-seg-tabs" style={{ width: '100%' }}>
        <button type="button" className={`pax-seg-btn ${tab === 'overview' ? 'active' : ''}`} onClick={() => switchTab('overview')}>
          <Plane size={14} style={{ verticalAlign: 'middle', marginRight: '5px' }} />
          Flight Status
        </button>
        <button type="button" className={`pax-seg-btn ${tab === 'boarding' ? 'active' : ''}`} onClick={() => switchTab('boarding')}>
          <QrCode size={14} style={{ verticalAlign: 'middle', marginRight: '5px' }} />
          Boarding Pass
        </button>
        <button type="button" className={`pax-seg-btn ${tab === 'baggage' ? 'active' : ''}`} onClick={() => switchTab('baggage')}>
          <Luggage size={14} style={{ verticalAlign: 'middle', marginRight: '5px' }} />
          Baggage Tracker
        </button>
        <button type="button" className={`pax-seg-btn ${tab === 'recovery' ? 'active' : ''}`} onClick={() => switchTab('recovery')}>
          <RefreshCw size={14} style={{ verticalAlign: 'middle', marginRight: '5px' }} />
          Recovery & Vouchers
        </button>
      </div>

      {tab === 'overview' && (
        <div className="grid grid-2">
          <div className="pax-card">
            <h3 style={{ margin: '0 0 12px', fontSize: '17px', fontWeight: 800 }}>
              Live Flight Schedule & Gate Status
            </h3>
            <div style={{ display: 'grid', gap: '10px', fontSize: '14px' }}>
              <div>
                <strong>Airline & Aircraft:</strong> {booking.airline_name} ({f.aircraft_type})
              </div>
              <div>
                <strong>Scheduled Departure:</strong> {formatDateTime(f.scheduled_departure)}
              </div>
              <div>
                <strong>Estimated Departure:</strong> {formatDateTime(f.estimated_departure)}{' '}
                {f.delay_minutes > 0 && (
                  <span style={{ color: '#d97706', fontWeight: 700 }}>(+{f.delay_minutes}m)</span>
                )}
              </div>
              <div>
                <strong>Estimated Arrival:</strong> {formatDateTime(f.estimated_arrival)}
              </div>
              <div>
                <strong>Terminal / Gate:</strong> {f.terminal} / Gate {f.gate} (Boarding:{' '}
                {f.boarding_status || booking.boarding_status})
              </div>
              <div>
                <strong>Reservation Reference:</strong> <span className="mono">{booking.pnr}</span>{' '}
                (Legacy: <span className="mono">{booking.legacy_record_locator}</span>)
              </div>
            </div>
          </div>

          <div className="pax-card">
            <h3 style={{ margin: '0 0 12px', fontSize: '17px', fontWeight: 800 }}>
              Traveler, Connection & Entitlements
            </h3>
            <div style={{ display: 'grid', gap: '10px', fontSize: '14px' }}>
              <div>
                <strong>Passenger:</strong> {booking.passenger_name}
              </div>
              <div>
                <strong>Contact:</strong> {booking.passenger_email} • {booking.passenger_phone || 'N/A'}
              </div>
              <div>
                <strong>Baggage Tag:</strong> <span className="mono">{booking.baggage_tag}</span>
              </div>
              {booking.connecting_flight && (
                <div className="alert-banner alert-sky" style={{ marginBottom: 0 }}>
                  <div>
                    <strong>Onward Connection:</strong> {booking.connecting_flight.flight_number} (
                    {booking.connecting_flight.origin_code} → {booking.connecting_flight.destination_code} @{' '}
                    {formatTime(booking.connecting_flight.estimated_departure)})
                    {booking.connection_risk ? ` — ${booking.connection_risk.summary}` : ''}
                  </div>
                </div>
              )}
              <div style={{ fontSize: '13px', color: 'var(--pax-muted)' }}>
                <strong>Voucher Policy Status:</strong> {booking.voucher_eligibility.reason}
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === 'boarding' && <BoardingPassPage booking={booking} />}
      {tab === 'baggage' && <BaggageTrackerPage baggage={baggage} error={baggageErr} />}
      {tab === 'recovery' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
          {disrupted ? (
            <>
              <DisruptionRecoveryPage
                booking={booking}
                refreshKey={refreshKey}
                onUpdated={onUpdated}
              />
              <RebookingPage booking={booking} onRebooked={onUpdated} />
              <VoucherWalletPage booking={booking} onUpdated={onUpdated} />
            </>
          ) : (
            <>
              <div className="pax-card" style={{ display: 'flex', alignItems: 'flex-start', gap: '14px' }}>
                <div
                  style={{
                    width: '40px',
                    height: '40px',
                    borderRadius: '10px',
                    background: '#eff6ff',
                    color: '#1d4ed8',
                    display: 'grid',
                    placeItems: 'center',
                    flexShrink: 0,
                  }}
                >
                  <Lock size={19} />
                </div>
                <div>
                  <h3 style={{ margin: '0 0 4px', fontSize: '17px', fontWeight: 800, color: 'var(--pax-navy-900)' }}>
                    Recovery &amp; Vouchers Available Only During Delays or Cancellations
                  </h3>
                  <p style={{ margin: 0, fontSize: '14px', color: 'var(--pax-muted)', lineHeight: 1.55 }}>
                    Flight <strong>{f.flight_number}</strong> ({f.origin_code} → {f.destination_code}) is
                    currently <strong>{f.status.replace('_', ' ')}</strong>. Alternative rebooking activates if
                    your flight is delayed or cancelled, and QR-code food &amp; hotel vouchers unlock
                    automatically whenever a flight delay crosses 2 hours.
                  </p>
                </div>
              </div>
              {booking.vouchers.length > 0 && (
                <VoucherWalletPage booking={booking} onUpdated={onUpdated} />
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
};

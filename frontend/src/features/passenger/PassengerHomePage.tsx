import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  Bell,
  Briefcase,
  Luggage,
  Plane,
  QrCode,
  Search,
  Sparkles,
  Ticket,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { AirportSearchInput } from './components/AirportSearchInput';
import { formatDateTime, formatTime } from '../../utils/format';
import type { Airport, BookingDetail, NotificationItem, UserSummary } from '../../types';

interface Props {
  user: UserSummary;
  bookings: BookingDetail[];
  notifications: NotificationItem[];
  loading: boolean;
}

function getGreeting(): string {
  const hr = new Date().getHours();
  if (hr < 12) return 'Good morning';
  if (hr < 17) return 'Good afternoon';
  return 'Good evening';
}

export const PassengerHomePage: React.FC<Props> = ({
  user,
  bookings,
  notifications,
  loading,
}) => {
  const navigate = useNavigate();
  const [airports, setAirports] = useState<Airport[]>([]);
  const [tripType, setTripType] = useState<'oneway' | 'roundtrip'>('oneway');
  const [origin, setOrigin] = useState('TRV');
  const [destination, setDestination] = useState('DEL');
  const todayStr = new Date(Date.now() - new Date().getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
  const [departureDate, setDepartureDate] = useState(todayStr);
  const [returnDate, setReturnDate] = useState('');
  const [passengers, setPassengers] = useState(1);

  useEffect(() => {
    api.getAirports().then(setAirports).catch(() => {});
  }, []);

  const handleSwap = () => {
    setOrigin(destination);
    setDestination(origin);
  };

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const qs = new URLSearchParams();
    if (origin) qs.set('origin', origin);
    if (destination) qs.set('destination', destination);
    if (departureDate) qs.set('date', departureDate);
    if (tripType === 'roundtrip' && returnDate) qs.set('returnDate', returnDate);
    qs.set('tripType', tripType);
    qs.set('passengers', String(passengers));
    navigate(`/passenger/book?${qs.toString()}`);
  };

  const disruptedBookings = bookings.filter(
    (b) => b.active_flight.status === 'DELAYED' || b.active_flight.status === 'CANCELLED'
  );
  const upcomingBookings = bookings.filter(
    (b) => b.active_flight.status !== 'LANDED' && b.booking_status !== 'CANCELLED'
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Welcome & Premium Flight Search Hero */}
      <section className="pax-hero">
        <div className="pax-hero-accent" />
        <div style={{ position: 'relative', zIndex: 1 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '12px' }}>
            <div>
              <div style={{ fontSize: '13px', opacity: 0.85, fontWeight: 500 }}>
                {getGreeting()}, {user.full_name}
              </div>
              <h1 style={{ margin: '6px 0 4px', fontSize: '26px', fontWeight: 800 }}>
                Where are you flying next?
              </h1>
              <p style={{ margin: 0, fontSize: '13px', opacity: 0.8 }}>
                Compare Air India, IndiGo, Akasa Air, SpiceJet & Emirates with live AI disruption protection.
              </p>
            </div>
            {bookings.length > 0 && (
              <Link
                to={`/passenger/trips/${bookings[0].id}`}
                className="btn"
                style={{ background: 'rgba(255,255,255,0.14)', color: '#fff', border: '1px solid rgba(255,255,255,0.2)' }}
              >
                Active PNR: <span className="mono">{bookings[0].pnr}</span>
                <ArrowRight size={15} />
              </Link>
            )}
          </div>

          <form onSubmit={handleSearch} className="pax-search-panel">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '14px' }}>
              <div className="pax-seg-tabs">
                <button
                  type="button"
                  className={`pax-seg-btn ${tripType === 'oneway' ? 'active' : ''}`}
                  onClick={() => setTripType('oneway')}
                >
                  One-Way
                </button>
                <button
                  type="button"
                  className={`pax-seg-btn ${tripType === 'roundtrip' ? 'active' : ''}`}
                  onClick={() => setTripType('roundtrip')}
                >
                  Round-Trip
                </button>
              </div>
              <span style={{ fontSize: '12px', color: 'var(--pax-muted)', fontWeight: 500 }}>
                Simulated inventory across {airports.length || 5} connected airports
              </span>
            </div>

            <div className="grid grid-4" style={{ gap: '12px', alignItems: 'end' }}>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'end', gridColumn: 'span 2' }}>
                <div style={{ flex: 1 }}>
                  <AirportSearchInput
                    label="From"
                    value={origin}
                    airports={airports}
                    onChange={setOrigin}
                  />
                </div>
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={handleSwap}
                  aria-label="Swap origin and destination"
                  title="Swap Origin & Destination"
                  style={{ minHeight: '44px', padding: '0 12px', flexShrink: 0 }}
                >
                  <ArrowLeftRight size={16} />
                </button>
                <div style={{ flex: 1 }}>
                  <AirportSearchInput
                    label="To"
                    value={destination}
                    airports={airports}
                    onChange={setDestination}
                  />
                </div>
              </div>

              <div>
                <label className="label">Departure Date</label>
                <input
                  className="input"
                  style={{ minHeight: '44px' }}
                  type="date"
                  min={todayStr}
                  value={departureDate}
                  onChange={(e) => setDepartureDate(e.target.value)}
                  required
                />
              </div>

              <div>
                <label className="label">Travelers</label>
                <select
                  className="select"
                  style={{ minHeight: '44px' }}
                  value={passengers}
                  onChange={(e) => setPassengers(Number(e.target.value))}
                >
                  {[1, 2, 3, 4, 5, 6].map((n) => (
                    <option key={n} value={n}>
                      {n} {n === 1 ? 'Passenger' : 'Passengers'}
                    </option>
                  ))}
                </select>
              </div>

              {tripType === 'roundtrip' && (
                <div>
                  <label className="label">Return Date</label>
                  <input
                    className="input"
                    style={{ minHeight: '44px' }}
                    type="date"
                    min={departureDate || undefined}
                    value={returnDate}
                    onChange={(e) => setReturnDate(e.target.value)}
                  />
                </div>
              )}

              <div style={{ gridColumn: tripType === 'roundtrip' ? 'span 3' : '1 / -1', display: 'flex', justifyContent: 'flex-end' }}>
                <button className="btn pax-btn-royal" type="submit" style={{ width: '100%', maxWidth: '260px' }}>
                  <Search size={16} />
                  Search Flights
                </button>
              </div>
            </div>
          </form>
        </div>
      </section>

      {/* Active Disruption Alerts */}
      {disruptedBookings.map((b) => (
        <div
          key={b.id}
          className={`alert-banner ${b.active_flight.status === 'CANCELLED' ? 'alert-red' : 'alert-amber'}`}
          style={{ marginBottom: 0, borderRadius: '16px' }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <AlertTriangle size={22} style={{ flexShrink: 0 }} />
            <div>
              <div style={{ fontWeight: 700, fontSize: '15px' }}>
                Disruption Alert: {b.airline_name} {b.active_flight.flight_number} ({b.active_flight.origin_code} →{' '}
                {b.active_flight.destination_code}) is {b.active_flight.status}
                {b.active_flight.delay_minutes > 0 ? ` (+${b.active_flight.delay_minutes} min)` : ''}
              </div>
              <div style={{ fontSize: '13px', opacity: 0.92 }}>
                PNR <span className="mono">{b.pnr}</span> •{' '}
                {b.active_flight.disruption_reason || 'Airline operations issued an update.'}
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <Link to={`/passenger/trips/${b.id}`} className="btn btn-primary" style={{ minHeight: '40px' }}>
              View Recovery
            </Link>
            <Link to="/passenger/assist" className="btn pax-btn-violet" style={{ minHeight: '40px' }}>
              <Sparkles size={14} /> Ask AI Assist
            </Link>
          </div>
        </div>
      ))}

      {/* Upcoming Trips or Premium Empty State */}
      <section className="pax-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px', flexWrap: 'wrap', gap: '10px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '9px' }}>
            <Briefcase size={19} color="var(--pax-royal-600)" />
            <h2 style={{ margin: 0, fontSize: '18px', fontWeight: 800 }}>Upcoming Trips</h2>
          </div>
          {bookings.length > 0 && (
            <Link to="/passenger/trips" style={{ fontSize: '13px', fontWeight: 700, color: 'var(--pax-royal-600)', textDecoration: 'none' }}>
              View All Trips ({bookings.length}) →
            </Link>
          )}
        </div>

        {loading ? (
          <div className="grid grid-2">
            <div className="pax-skeleton" style={{ height: '132px' }} />
            <div className="pax-skeleton" style={{ height: '132px' }} />
          </div>
        ) : upcomingBookings.length === 0 ? (
          <div
            style={{
              textAlign: 'center',
              padding: '28px 16px',
              borderRadius: '14px',
              background: '#f8fafc',
              border: '1px dashed #cbd5e1',
            }}
          >
            <svg
              width="86"
              height="56"
              viewBox="0 0 86 56"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
              aria-hidden="true"
              style={{ marginBottom: '8px' }}
            >
              <path d="M8 42C24 20 62 20 78 42" stroke="#93c5fd" strokeWidth="2.5" strokeDasharray="5 5" strokeLinecap="round" />
              <circle cx="8" cy="42" r="4" fill="#2563eb" />
              <circle cx="78" cy="42" r="4" fill="#7c3aed" />
              <path d="M43 12L49 23H45V30H41V23H37L43 12Z" fill="#0b1e3d" />
            </svg>
            <h3 style={{ margin: '0 0 6px', fontSize: '19px', fontWeight: 800, color: 'var(--pax-navy-900)' }}>
              Your next adventure starts here
            </h3>
            <p style={{ margin: '0 auto 16px', maxWidth: '420px', fontSize: '13px', color: 'var(--pax-muted)' }}>
              Search simulated multi-airline schedules, reserve a seat, receive a digital boarding pass, and travel with AI disruption recovery.
            </p>
            <Link to="/passenger/book" className="btn pax-btn-royal">
              <Plane size={16} />
              Book Your Flight
            </Link>
          </div>
        ) : (
          <div className="grid grid-2">
            {upcomingBookings.slice(0, 4).map((b) => {
              const f = b.active_flight;
              return (
                <div
                  key={b.id}
                  className="pax-card pax-card-interactive"
                  style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span className="badge badge-sky">
                        {b.airline_name} ({b.airline_code})
                      </span>
                      <span className="mono" style={{ fontWeight: 700, fontSize: '13px' }}>
                        {f.flight_number}
                      </span>
                    </div>
                    <StatusBadge status={f.status} />
                  </div>

                  <div className="pax-route-line">
                    <div>
                      <div style={{ fontSize: '20px', fontWeight: 800 }}>{f.origin_code}</div>
                      <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>{formatTime(f.estimated_departure)}</div>
                    </div>
                    <div className="pax-route-track" />
                    <Plane size={16} color="var(--pax-royal-600)" />
                    <div className="pax-route-track" />
                    <div style={{ textAlign: 'right' }}>
                      <div style={{ fontSize: '20px', fontWeight: 800 }}>{f.destination_code}</div>
                      <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>{formatTime(f.estimated_arrival)}</div>
                    </div>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', color: 'var(--pax-muted)', borderTop: '1px solid var(--pax-border)', paddingTop: '10px', flexWrap: 'wrap', gap: '8px' }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                      <div>
                        PNR <strong className="mono" style={{ color: 'var(--pax-text)' }}>{b.pnr}</strong> •{' '}
                        Seat <strong>{b.seat_number}</strong> • {formatDateTime(f.estimated_departure)}
                      </div>
                      <Link
                        to={`/passenger/trips/${b.id}?tab=baggage`}
                        style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', textDecoration: 'none', color: 'var(--pax-muted)' }}
                      >
                        <Luggage size={13} color="var(--pax-royal-600)" />
                        <span>Baggage:</span>
                        <StatusBadge status={b.baggage_status || 'NOT_RECEIVED'} />
                      </Link>
                    </div>
                    <Link
                      to={`/passenger/trips/${b.id}`}
                      className="btn btn-outline"
                      style={{ padding: '6px 12px', minHeight: '34px', fontSize: '12px' }}
                    >
                      View Details →
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* AI Travel Assist Spotlight + Quick Shortcuts + Recent Activity */}
      <div className="grid grid-2">
        <div className="pax-assist-banner" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: '14px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--pax-violet-600)', fontWeight: 700, fontSize: '12px', letterSpacing: '0.05em' }}>
              <Sparkles size={15} /> AI TRAVEL ASSIST
            </div>
            <h3 style={{ margin: '6px 0 6px', fontSize: '19px', fontWeight: 800, color: 'var(--pax-navy-900)' }}>
              Instant Airline Policy & Recovery Guidance
            </h3>
            <p style={{ margin: 0, fontSize: '13px', color: '#475569', lineHeight: 1.55 }}>
              Ask about delay compensation, meal/hotel eligibility, alternative flights, or baggage status—strictly verified against your airline&apos;s active policy manual and live PNR data.
            </p>
          </div>
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            <Link to="/passenger/assist" className="btn pax-btn-violet">
              <Sparkles size={15} /> Open AI Travel Assist
            </Link>
          </div>
        </div>

        <div className="pax-card">
          <h3 style={{ margin: '0 0 12px', fontSize: '16px', fontWeight: 800 }}>Quick Services</h3>
          <div className="grid grid-2" style={{ gap: '10px' }}>
            <Link to="/passenger/book" className="btn btn-outline" style={{ justifyContent: 'flex-start', minHeight: '44px' }}>
              <Search size={16} color="var(--pax-royal-600)" /> Book a Flight
            </Link>
            <Link
              to={bookings[0] ? `/passenger/trips/${bookings[0].id}?tab=boarding` : '/passenger/trips'}
              className="btn btn-outline"
              style={{ justifyContent: 'flex-start', minHeight: '44px' }}
            >
              <QrCode size={16} color="var(--pax-royal-600)" /> Boarding Pass
            </Link>
            <Link
              to={bookings[0] ? `/passenger/trips/${bookings[0].id}?tab=baggage` : '/passenger/trips'}
              className="btn btn-outline"
              style={{ justifyContent: 'flex-start', minHeight: '44px' }}
            >
              <Luggage size={16} color="var(--pax-royal-600)" /> Baggage Tracker
            </Link>
            <Link
              to={bookings[0] ? `/passenger/trips/${bookings[0].id}?tab=recovery` : '/passenger/assist'}
              className="btn btn-outline"
              style={{ justifyContent: 'flex-start', minHeight: '44px' }}
            >
              <Ticket size={16} color="var(--pax-violet-600)" /> Vouchers & Recovery
            </Link>
          </div>
        </div>
      </div>

      {/* Recent Travel Activity */}
      <section className="pax-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Bell size={17} color="var(--pax-royal-600)" />
            <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 800 }}>Recent Travel Activity</h3>
          </div>
          <Link to="/passenger/notifications" style={{ fontSize: '12px', fontWeight: 700, color: 'var(--pax-royal-600)', textDecoration: 'none' }}>
            All Notifications →
          </Link>
        </div>

        {notifications.length === 0 ? (
          <div style={{ fontSize: '13px', color: 'var(--pax-muted)' }}>
            Booking confirmations, check-in updates, gate changes, and recovery alerts will appear here.
          </div>
        ) : (
          <div style={{ display: 'grid', gap: '8px' }}>
            {notifications.slice(0, 4).map((n) => (
              <div
                key={n.id}
                style={{
                  padding: '10px 12px',
                  borderRadius: '10px',
                  background: '#f8fafc',
                  border: '1px solid var(--pax-border)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: '10px',
                  flexWrap: 'wrap',
                }}
              >
                <div>
                  <strong style={{ fontSize: '13px' }}>{n.title}</strong>
                  <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>{n.message}</div>
                </div>
                <span style={{ fontSize: '11px', color: 'var(--pax-muted)' }}>
                  {formatDateTime(n.created_at)}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};

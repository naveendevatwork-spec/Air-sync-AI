import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeftRight,
  Calendar,
  CheckCircle2,
  Luggage,
  Plane,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { AirportSearchInput } from './components/AirportSearchInput';
import { formatDuration, formatTime } from '../../utils/format';
import type { Airport, BookingDetail, Flight, SeatItem, UserSummary } from '../../types';

const SUPPORTED_AIRLINES = [
  { code: '6E', name: 'IndiGo' },
  { code: 'AI', name: 'Air India' },
  { code: 'QP', name: 'Akasa Air' },
  { code: 'SG', name: 'SpiceJet' },
];

function getLocalToday(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function formatShortDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
}

interface Props {
  user: UserSummary;
  onBookingConfirmed: (bookingId: string) => Promise<void>;
}

export const BookFlightPage: React.FC<Props> = ({ user, onBookingConfirmed }) => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const today = getLocalToday();
  const [airports, setAirports] = useState<Airport[]>([]);
  const [origin, setOrigin] = useState(searchParams.get('origin') || 'TRV');
  const [destination, setDestination] = useState(searchParams.get('destination') || 'DEL');
  const [date, setDate] = useState(searchParams.get('date') || today);
  const [airlineCode, setAirlineCode] = useState('');
  const [passengers, setPassengers] = useState(Number(searchParams.get('passengers') || 1));

  const [flights, setFlights] = useState<Flight[]>([]);
  const [summary, setSummary] = useState({ total: 0, oag: 0, staff: 0 });
  const [oagWarning, setOagWarning] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Selected flight & multi-step simulated checkout state
  const [selectedFlight, setSelectedFlight] = useState<Flight | null>(null);
  const [seats, setSeats] = useState<SeatItem[]>([]);
  const [loadingSeats, setLoadingSeats] = useState(false);
  const [selectedSeat, setSelectedSeat] = useState('');
  const [checkInBag, setCheckInBag] = useState(true);
  const [step, setStep] = useState<'results' | 'details' | 'review' | 'confirmed'>('results');
  const [travelerName, setTravelerName] = useState(user.full_name);
  const [travelerPhone, setTravelerPhone] = useState(user.phone || '+91-9876543210');
  const [submitting, setSubmitting] = useState(false);
  const [confirmedBooking, setConfirmedBooking] = useState<BookingDetail | null>(null);

  const runSearch = async (overrides?: {
    origin?: string;
    destination?: string;
    date?: string;
    airline_code?: string;
    passengers?: number;
  }) => {
    setLoading(true);
    setError(null);
    setOagWarning(null);
    const qOrig = (overrides?.origin ?? origin).trim().toUpperCase();
    const qDest = (overrides?.destination ?? destination).trim().toUpperCase();
    const qDate = overrides?.date ?? date;
    const qAirline = overrides?.airline_code ?? airlineCode;
    const qPax = overrides?.passengers ?? passengers;

    try {
      const res = await api.searchFlights({
        origin: qOrig || undefined,
        destination: qDest || undefined,
        date: qDate || undefined,
        airline_code: qAirline || undefined,
        passengers: qPax,
        include_oag: Boolean(qOrig && qDest),
      });
      const list = res.flights ?? res.bookable_flights ?? [];
      setFlights(list);
      setSummary({
        total: res.total_count ?? list.length,
        oag: res.oag_count ?? list.filter((f) => f.source_type === 'OAG_LIVE' || f.is_live_external).length,
        staff: res.staff_count ?? list.filter((f) => f.source_type !== 'OAG_LIVE' && !f.is_live_external).length,
      });
      if (res.oag_status === 'unavailable' && res.oag_error) {
        setOagWarning(res.oag_error);
      }
    } catch (err) {
      setFlights([]);
      setSummary({ total: 0, oag: 0, staff: 0 });
      setError(err instanceof Error ? err.message : 'Unable to search flights.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    api.getAirports().then(setAirports).catch(() => {});
    void runSearch();
  }, []);

  const handleSelectFlight = async (f: Flight) => {
    setSelectedFlight(f);
    setStep('details');
    setError(null);
    setLoadingSeats(true);
    try {
      const list = await api.getFlightSeats(f.id.startsWith('oag:') ? f.id : f.flight_number);
      setSeats(list);
      const firstOpen = list.find((s) => s.is_available);
      setSelectedSeat(firstOpen?.seat_number || '');
    } catch {
      setSeats([]);
    } finally {
      setLoadingSeats(false);
    }
  };

  const handleConfirmBooking = async () => {
    if (!selectedFlight) return;
    setSubmitting(true);
    setError(null);
    try {
      if (travelerName.trim() !== user.full_name || travelerPhone.trim() !== (user.phone || '')) {
        await api.updateProfile({
          full_name: travelerName.trim(),
          phone: travelerPhone.trim(),
        }).catch(() => {});
      }
      const created = await api.createBooking({
        flight_ref: selectedFlight.id.startsWith('oag:') ? selectedFlight.id : selectedFlight.flight_number,
        seat_number: selectedSeat || undefined,
        check_in_baggage: checkInBag,
      });
      setConfirmedBooking(created);
      setStep('confirmed');
      await onBookingConfirmed(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to confirm simulated booking.');
    } finally {
      setSubmitting(false);
    }
  };

  if (step === 'confirmed' && confirmedBooking) {
    const bookedFlightSrcLabel =
      confirmedBooking.booked_flight_source === 'OAG_LIVE' ||
      confirmedBooking.active_flight.source_type === 'OAG_LIVE'
        ? 'OAG Live Schedule'
        : 'Airline Schedule';
    return (
      <div className="pax-card" style={{ maxWidth: '720px', margin: '0 auto', textAlign: 'center', padding: '32px 24px' }}>
        <div
          style={{
            width: '60px',
            height: '60px',
            borderRadius: '50%',
            background: '#d1fae5',
            color: '#059669',
            display: 'grid',
            placeItems: 'center',
            margin: '0 auto 14px',
          }}
        >
          <CheckCircle2 size={32} />
        </div>
        <span className="badge badge-amber" style={{ marginBottom: '10px' }}>
          SIMULATED RESERVATION CONFIRMED
        </span>
        <h2 style={{ margin: '4px 0 8px', fontSize: '24px', fontWeight: 800 }}>
          You&apos;re booked on {confirmedBooking.airline_name} {confirmedBooking.active_flight.flight_number}!
        </h2>
        <p style={{ color: 'var(--pax-muted)', fontSize: '14px', margin: '0 auto 16px', maxWidth: '520px' }}>
          Booking reference <strong className="mono">{confirmedBooking.pnr}</strong> has been saved
          (Seat <strong>{confirmedBooking.seat_number}</strong> • Baggage Tag{' '}
          <span className="mono">{confirmedBooking.baggage_tag}</span>).
        </p>

        <div style={{ display: 'flex', justifyContent: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '16px' }}>
          <span className="badge badge-sky">Flight Source: {bookedFlightSrcLabel}</span>
          <span className="badge badge-slate">
            Fare Source: {confirmedBooking.booked_fare_source === 'LIVE_FARE' ? 'Live Fare' : 'Simulated Fare'}
          </span>
        </div>

        <div className="alert-banner alert-sky" style={{ textAlign: 'left', marginBottom: '20px' }}>
          <span>
            <strong>Simulation Notice:</strong> This is a simulated reservation stored in our backend database. No live airline payment or commercial ticket issuance occurred.
          </span>
        </div>

        <div style={{ display: 'flex', gap: '10px', justifyContent: 'center', flexWrap: 'wrap' }}>
          <button
            className="btn pax-btn-royal"
            onClick={() => navigate(`/passenger/trips/${confirmedBooking.id}`)}
          >
            View in My Trips &amp; Boarding Pass
          </button>
          <button
            className="btn btn-outline"
            onClick={() => {
              setConfirmedBooking(null);
              setSelectedFlight(null);
              setStep('results');
              void runSearch();
            }}
          >
            Book Another Flight
          </button>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      {/* Unified Flight Search Bar */}
      <div className="pax-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '14px' }}>
          <div>
            <h1 style={{ margin: 0, fontSize: '21px', fontWeight: 800 }}>Search &amp; Book Flights</h1>
            <div style={{ fontSize: '13px', color: 'var(--pax-muted)' }}>
              Search live OAG schedules &amp; airline flights across IndiGo, Air India, Akasa Air &amp; SpiceJet
            </div>
          </div>
          {step !== 'results' && (
            <button
              className="btn btn-outline"
              onClick={() => {
                setStep('results');
                setError(null);
              }}
            >
              ← Back to Flight Results
            </button>
          )}
        </div>

        {step === 'results' && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void runSearch();
            }}
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: '10px',
              alignItems: 'flex-end',
            }}
          >
            <div style={{ flex: '1.3 1 135px', minWidth: '130px' }}>
              <AirportSearchInput label="Origin" value={origin} airports={airports} onChange={setOrigin} />
            </div>

            <button
              type="button"
              className="btn btn-outline"
              style={{ height: '44px', width: '38px', padding: 0, flexShrink: 0 }}
              onClick={() => {
                setOrigin(destination);
                setDestination(origin);
              }}
              aria-label="Swap airports"
              title="Swap Origin & Destination"
            >
              <ArrowLeftRight size={15} />
            </button>

            <div style={{ flex: '1.3 1 135px', minWidth: '130px' }}>
              <AirportSearchInput label="Destination" value={destination} airports={airports} onChange={setDestination} />
            </div>

            <div style={{ flex: '1 1 125px', minWidth: '122px' }}>
              <label className="label">Departure Date</label>
              <input
                className="input"
                type="date"
                min={today}
                style={{ height: '44px' }}
                value={date}
                onChange={(e) => setDate(e.target.value)}
                required
              />
            </div>

            <div style={{ flex: '1 1 125px', minWidth: '122px' }}>
              <label className="label">Airline</label>
              <select
                className="select"
                style={{ height: '44px' }}
                value={airlineCode}
                onChange={(e) => setAirlineCode(e.target.value)}
              >
                <option value="">All Airlines</option>
                {SUPPORTED_AIRLINES.map((a) => (
                  <option key={a.code} value={a.code}>
                    {a.name} ({a.code})
                  </option>
                ))}
              </select>
            </div>

            <div style={{ flex: '0.9 1 120px', minWidth: '115px' }}>
              <label className="label">Passengers</label>
              <select
                className="select"
                style={{ height: '44px' }}
                value={passengers}
                onChange={(e) => setPassengers(Number(e.target.value))}
              >
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <option key={n} value={n}>{n} {n === 1 ? 'Passenger' : 'Passengers'}</option>
                ))}
              </select>
            </div>

            <button
              className="btn pax-btn-royal"
              type="submit"
              disabled={loading}
              style={{ height: '44px', padding: '0 16px', flexShrink: 0, whiteSpace: 'nowrap' }}
            >
              <Search size={15} /> {loading ? 'Searching...' : 'Find Flights'}
            </button>
          </form>
        )}

        {error && (
          <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>
            <AlertCircle size={17} />
            <span>{error}</span>
          </div>
        )}
      </div>

      {/* Step 1: Unified Flight Results */}
      {step === 'results' && (
        <>
          {oagWarning && (
            <div className="alert-banner alert-amber" style={{ marginBottom: 0 }}>
              <AlertTriangle size={17} style={{ flexShrink: 0 }} />
              <span>{oagWarning} Showing available staff-created schedules for your search.</span>
            </div>
          )}

          {!loading && !error && (
            <div
              className="pax-card"
              style={{
                padding: '12px 18px',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: '8px',
                fontSize: '13px',
                fontWeight: 600,
                color: 'var(--pax-navy-900)',
              }}
            >
              <span>
                <strong>{summary.total}</strong> {summary.total === 1 ? 'flight' : 'flights'} available
                {summary.oag > 0 && (
                  <>
                    {' '}• <span style={{ color: 'var(--pax-royal-600)' }}>{summary.oag} live OAG schedules</span>
                  </>
                )}
              </span>
              <span style={{ fontSize: '12px', fontWeight: 500, color: 'var(--pax-muted)' }}>
                {origin && destination ? `${origin.toUpperCase()} → ${destination.toUpperCase()}` : 'All Routes'} •{' '}
                {date ? formatShortDate(date) : 'All Dates'} • {passengers} Pax
              </span>
            </div>
          )}

          {loading ? (
            <div style={{ display: 'grid', gap: '12px' }}>
              <div className="pax-skeleton" style={{ height: '116px' }} />
              <div className="pax-skeleton" style={{ height: '116px' }} />
              <div className="pax-skeleton" style={{ height: '116px' }} />
            </div>
          ) : flights.length === 0 ? (
            <div className="pax-card" style={{ textAlign: 'center', padding: '32px' }}>
              <h3 style={{ margin: '0 0 6px' }}>No matching flights found</h3>
              <p style={{ color: 'var(--pax-muted)', fontSize: '13px', marginBottom: '14px' }}>
                No flights from IndiGo, Air India, Akasa Air, or SpiceJet matched{' '}
                <strong>{origin || 'ANY'} → {destination || 'ANY'}</strong> on{' '}
                <strong>{date || 'selected date'}</strong> for {passengers} passenger(s).
              </p>
              <button
                className="btn btn-outline"
                onClick={() => {
                  setAirlineCode('');
                  void runSearch({ airline_code: '' });
                }}
              >
                Reset Airline Filter
              </button>
            </div>
          ) : (
            <div style={{ display: 'grid', gap: '12px' }}>
              {flights.map((f) => {
                const durMin =
                  f.duration_minutes ??
                  Math.max(
                    30,
                    Math.round(
                      (new Date(f.estimated_arrival).getTime() -
                        new Date(f.estimated_departure).getTime()) /
                        60000
                    )
                  );
                const estTotal = Math.round(f.base_fare * passengers);
                const isOag = f.source_type === 'OAG_LIVE' || f.is_live_external;
                const sourceLabel = isOag ? 'OAG Live Schedule' : 'Airline Schedule';
                const fareLabel = f.fare_source_label || (f.fare_source === 'LIVE_FARE' ? 'Live Fare' : 'Simulated Fare');
                const disabled = f.status === 'CANCELLED' || f.available_seats < passengers;
                const terminalGateText = [
                  f.terminal ? `Terminal ${f.terminal}` : null,
                  f.gate ? `Gate ${f.gate}` : null,
                ]
                  .filter(Boolean)
                  .join(' • ');

                return (
                  <div
                    key={f.id}
                    className="pax-card pax-card-interactive"
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      flexWrap: 'wrap',
                      gap: '16px',
                    }}
                  >
                    <div style={{ minWidth: '215px', maxWidth: '280px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                        <span className="badge badge-sky">
                          {f.airline_name || f.airline_code} ({f.airline_code})
                        </span>
                        <span className={`badge ${isOag ? 'badge-green' : 'badge-amber'}`}>
                          {sourceLabel}
                        </span>
                        <StatusBadge status={f.status} />
                      </div>
                      <div style={{ fontWeight: 800, fontSize: '17px', marginTop: '6px' }}>
                        {f.flight_number}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--pax-muted)', display: 'flex', alignItems: 'center', gap: '5px', marginTop: '2px' }}>
                        <Calendar size={12} /> {formatShortDate(f.scheduled_departure)}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--pax-muted)', marginTop: '2px' }}>
                        Aircraft: {f.aircraft_type || 'Not available'} •{' '}
                        {terminalGateText || 'Terminal/Gate: Not available'}
                      </div>
                    </div>

                    <div className="pax-route-line" style={{ flex: '1 1 240px', maxWidth: '380px' }}>
                      <div>
                        <div style={{ fontSize: '19px', fontWeight: 800 }}>{formatTime(f.estimated_departure)}</div>
                        <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--pax-muted)' }}>{f.origin_code}</div>
                      </div>
                      <div style={{ flex: 1, textAlign: 'center' }}>
                        <div style={{ fontSize: '11px', color: 'var(--pax-muted)', marginBottom: '4px' }}>
                          {formatDuration(durMin)} • {f.stops === 0 ? 'Nonstop' : `${f.stops} stop`}
                        </div>
                        <div className="pax-route-track" />
                      </div>
                      <div style={{ textAlign: 'right' }}>
                        <div style={{ fontSize: '19px', fontWeight: 800 }}>{formatTime(f.estimated_arrival)}</div>
                        <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--pax-muted)' }}>{f.destination_code}</div>
                      </div>
                    </div>

                    <div style={{ textAlign: 'right', minWidth: '165px' }}>
                      <div style={{ fontSize: '20px', fontWeight: 800, color: 'var(--pax-navy-900)' }}>
                        ${estTotal}
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '6px', margin: '4px 0 8px' }}>
                        <span className={`badge ${f.fare_source === 'LIVE_FARE' ? 'badge-green' : 'badge-slate'}`} style={{ fontSize: '10px', padding: '2px 7px' }}>
                          {fareLabel}
                        </span>
                        <span style={{ fontSize: '11px', color: 'var(--pax-muted)' }}>
                          {f.available_seats} seats left
                        </span>
                      </div>
                      <button
                        className="btn pax-btn-royal"
                        style={{ minHeight: '40px', width: '100%' }}
                        disabled={disabled}
                        onClick={() => void handleSelectFlight(f)}
                      >
                        {disabled ? 'Unavailable' : 'Select Flight'}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {/* Step 2: Seat Selection & Passenger Details */}
      {step === 'details' && selectedFlight && (
        <div className="grid grid-2">
          <div className="pax-card">
            <h3 style={{ margin: '0 0 10px', fontSize: '17px', fontWeight: 800 }}>
              1. Select Seat on {selectedFlight.flight_number}
            </h3>
            {loadingSeats ? (
              <div className="pax-skeleton" style={{ height: '140px' }} />
            ) : (
              <div className="pax-seat-grid">
                {seats.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    disabled={!s.is_available}
                    onClick={() => setSelectedSeat(s.seat_number)}
                    className={`pax-seat-btn ${
                      !s.is_available ? 'taken' : selectedSeat === s.seat_number ? 'selected' : ''
                    }`}
                  >
                    <div>{s.seat_number}</div>
                    <div style={{ fontSize: '10px', opacity: 0.78 }}>{s.seat_position}</div>
                  </button>
                ))}
              </div>
            )}

            <div style={{ marginTop: '14px', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <input
                id="paxCheckBag"
                type="checkbox"
                checked={checkInBag}
                onChange={(e) => setCheckInBag(e.target.checked)}
              />
              <label htmlFor="paxCheckBag" style={{ fontSize: '13px', fontWeight: 500, display: 'flex', alignItems: 'center', gap: '6px' }}>
                <Luggage size={15} color="var(--pax-royal-600)" /> Add 1 Checked Baggage Tag
              </label>
            </div>
          </div>

          <div className="pax-card" style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <h3 style={{ margin: 0, fontSize: '17px', fontWeight: 800 }}>
              2. Confirm Traveler Information
            </h3>
            <div>
              <label className="label">Primary Traveler Full Name</label>
              <input
                className="input"
                value={travelerName}
                onChange={(e) => setTravelerName(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="label">Email Address</label>
              <input className="input" value={user.email} disabled />
            </div>
            <div>
              <label className="label">Contact Phone</label>
              <input
                className="input"
                value={travelerPhone}
                onChange={(e) => setTravelerPhone(e.target.value)}
              />
            </div>
            <button
              className="btn pax-btn-royal"
              style={{ marginTop: 'auto' }}
              disabled={!selectedSeat || !travelerName.trim()}
              onClick={() => setStep('review')}
            >
              Review Itinerary →
            </button>
          </div>
        </div>
      )}

      {/* Step 3: Itinerary Review & Simulated Booking Confirmation */}
      {step === 'review' && selectedFlight && (
        <div className="pax-card" style={{ maxWidth: '720px' }}>
          <h3 style={{ margin: '0 0 12px', fontSize: '19px', fontWeight: 800 }}>
            3. Review Itinerary &amp; Confirm Simulated Reservation
          </h3>

          <div className="alert-banner alert-amber">
            <ShieldCheck size={18} style={{ flexShrink: 0 }} />
            <span>
              <strong>Simulated Reservation Notice:</strong> This reservation uses simulated inventory. No live payment is processed and no commercial airline ticket is issued.
            </span>
          </div>

          <div
            style={{
              padding: '16px',
              borderRadius: '14px',
              background: '#f8fafc',
              border: '1px solid var(--pax-border)',
              display: 'grid',
              gap: '10px',
              marginBottom: '18px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
              <div>
                <div style={{ fontWeight: 800, fontSize: '16px' }}>
                  {selectedFlight.airline_name} ({selectedFlight.airline_code}) • {selectedFlight.flight_number}
                </div>
                <div style={{ fontSize: '13px', color: 'var(--pax-muted)' }}>
                  {formatShortDate(selectedFlight.scheduled_departure)} •{' '}
                  {selectedFlight.origin_code} ({formatTime(selectedFlight.estimated_departure)}) →{' '}
                  {selectedFlight.destination_code} ({formatTime(selectedFlight.estimated_arrival)})
                </div>
              </div>
              <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
                <span className="badge badge-sky">
                  {(selectedFlight.source_type === 'OAG_LIVE' || selectedFlight.is_live_external)
                    ? 'OAG Live Schedule'
                    : 'Airline Schedule'}
                </span>
                <span className="badge badge-slate">Seat {selectedSeat}</span>
              </div>
            </div>
            <div style={{ fontSize: '13px', borderTop: '1px solid var(--pax-border)', paddingTop: '10px' }}>
              Traveler: <strong>{travelerName}</strong> ({user.email}) • Baggage:{' '}
              <strong>{checkInBag ? '1 Checked Bag Included' : 'Carry-On Only'}</strong> •{' '}
              {selectedFlight.fare_source_label || 'Simulated Fare'}:{' '}
              <strong>${Math.round(selectedFlight.base_fare * passengers)}</strong>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
            <button className="btn btn-outline" onClick={() => setStep('details')}>
              ← Change Seat / Details
            </button>
            <button
              className="btn pax-btn-royal"
              disabled={submitting}
              onClick={() => void handleConfirmBooking()}
            >
              <Plane size={15} />
              {submitting ? 'Confirming Reservation...' : 'Confirm Simulated Booking'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

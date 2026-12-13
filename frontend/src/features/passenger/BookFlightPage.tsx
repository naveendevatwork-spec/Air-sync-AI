import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeftRight,
  CheckCircle2,
  Globe,
  Luggage,
  Plane,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { AirportSearchInput } from './components/AirportSearchInput';
import { formatDuration, formatTime } from '../../utils/format';
import type { Airline, Airport, BookingDetail, Flight, SeatItem, UserSummary } from '../../types';

interface Props {
  user: UserSummary;
  onBookingConfirmed: (bookingId: string) => Promise<void>;
}

export const BookFlightPage: React.FC<Props> = ({ user, onBookingConfirmed }) => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [airports, setAirports] = useState<Airport[]>([]);
  const [airlines, setAirlines] = useState<Airline[]>([]);
  const [origin, setOrigin] = useState(searchParams.get('origin') || 'TRV');
  const [destination, setDestination] = useState(searchParams.get('destination') || 'DEL');
  const [date, setDate] = useState(searchParams.get('date') || '');
  const [airlineCode, setAirlineCode] = useState('');
  const [passengers, setPassengers] = useState(Number(searchParams.get('passengers') || 1));

  const [bookable, setBookable] = useState<Flight[]>([]);
  const [oagSchedules, setOagSchedules] = useState<Flight[]>([]);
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

  const runSearch = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchFlights({
        origin: origin || undefined,
        destination: destination || undefined,
        date: date || undefined,
        airline_code: airlineCode || undefined,
        include_oag: Boolean(origin && destination),
      });
      setBookable(res.bookable_flights);
      setOagSchedules(res.oag_external_schedules);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to search flights.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    api.getAirports().then(setAirports).catch(() => {});
    api.getAirlines().then(setAirlines).catch(() => {});
    void runSearch();
  }, []);

  const handleSelectFlight = async (f: Flight) => {
    setSelectedFlight(f);
    setStep('details');
    setError(null);
    setLoadingSeats(true);
    try {
      const list = await api.getFlightSeats(f.flight_number);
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
        flight_ref: selectedFlight.flight_number,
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
        <p style={{ color: 'var(--pax-muted)', fontSize: '14px', margin: '0 auto 20px', maxWidth: '480px' }}>
          Booking reference <strong className="mono">{confirmedBooking.pnr}</strong> has been persisted
          to Supabase PostgreSQL (Seat <strong>{confirmedBooking.seat_number}</strong> • Baggage Tag{' '}
          <span className="mono">{confirmedBooking.baggage_tag}</span>).
        </p>

        <div className="alert-banner alert-sky" style={{ textAlign: 'left', marginBottom: '20px' }}>
          <span>
            <strong>Simulation Notice:</strong> This is a simulated hackathon booking stored in our backend database. No live airline payment or real ticket issuance occurred.
          </span>
        </div>

        <div style={{ display: 'flex', gap: '10px', justifyContent: 'center', flexWrap: 'wrap' }}>
          <button
            className="btn pax-btn-royal"
            onClick={() => navigate(`/passenger/trips/${confirmedBooking.id}`)}
          >
            View Trip & Boarding Pass
          </button>
          <button
            className="btn btn-outline"
            onClick={() => {
              setConfirmedBooking(null);
              setSelectedFlight(null);
              setStep('results');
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
      {/* Search Bar */}
      <div className="pax-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '14px' }}>
          <div>
            <h1 style={{ margin: 0, fontSize: '21px', fontWeight: 800 }}>Search & Book Flights</h1>
            <div style={{ fontSize: '13px', color: 'var(--pax-muted)' }}>
              Real multi-airline schedules & transactional simulated seat booking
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
            className="grid grid-4"
            style={{ gap: '12px', alignItems: 'end' }}
          >
            <div style={{ display: 'flex', gap: '8px', alignItems: 'end', gridColumn: 'span 2' }}>
              <div style={{ flex: 1 }}>
                <AirportSearchInput label="Origin" value={origin} airports={airports} onChange={setOrigin} />
              </div>
              <button
                type="button"
                className="btn btn-outline"
                style={{ minHeight: '44px', padding: '0 10px' }}
                onClick={() => {
                  setOrigin(destination);
                  setDestination(origin);
                }}
                aria-label="Swap airports"
              >
                <ArrowLeftRight size={15} />
              </button>
              <div style={{ flex: 1 }}>
                <AirportSearchInput label="Destination" value={destination} airports={airports} onChange={setDestination} />
              </div>
            </div>

            <div>
              <label className="label">Airline</label>
              <select
                className="select"
                style={{ minHeight: '44px' }}
                value={airlineCode}
                onChange={(e) => setAirlineCode(e.target.value)}
              >
                <option value="">All Airlines</option>
                {airlines.map((a) => (
                  <option key={a.id} value={a.code}>
                    {a.name} ({a.code})
                  </option>
                ))}
              </select>
            </div>

            <div style={{ display: 'flex', gap: '8px', alignItems: 'end' }}>
              <div style={{ flex: 1 }}>
                <label className="label">Passengers</label>
                <select
                  className="select"
                  style={{ minHeight: '44px' }}
                  value={passengers}
                  onChange={(e) => setPassengers(Number(e.target.value))}
                >
                  {[1, 2, 3, 4, 5, 6].map((n) => (
                    <option key={n} value={n}>{n} Pax</option>
                  ))}
                </select>
              </div>
              <button className="btn pax-btn-royal" type="submit" disabled={loading}>
                <Search size={15} /> Find
              </button>
            </div>
          </form>
        )}

        {error && (
          <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>
            <AlertCircle size={17} />
            <span>{error}</span>
          </div>
        )}
      </div>

      {/* Step 1: Flight Results */}
      {step === 'results' && (
        <>
          {loading ? (
            <div style={{ display: 'grid', gap: '12px' }}>
              <div className="pax-skeleton" style={{ height: '108px' }} />
              <div className="pax-skeleton" style={{ height: '108px' }} />
              <div className="pax-skeleton" style={{ height: '108px' }} />
            </div>
          ) : bookable.length === 0 ? (
            <div className="pax-card" style={{ textAlign: 'center', padding: '32px' }}>
              <h3 style={{ margin: '0 0 6px' }}>No direct flights found for this filter</h3>
              <p style={{ color: 'var(--pax-muted)', fontSize: '13px', marginBottom: '14px' }}>
                Try clearing the airline filter or checking another city pair such as TRV → DEL, BOM → DEL, BLR → DEL, or DEL → DXB.
              </p>
              <button
                className="btn btn-outline"
                onClick={() => {
                  setOrigin('');
                  setDestination('');
                  setAirlineCode('');
                  setDate('');
                }}
              >
                Show All Available Flights
              </button>
            </div>
          ) : (
            <div style={{ display: 'grid', gap: '12px' }}>
              {bookable.map((f) => {
                const durMin = Math.max(
                  30,
                  Math.round(
                    (new Date(f.estimated_arrival).getTime() -
                      new Date(f.estimated_departure).getTime()) /
                      60000
                  )
                );
                const estTotal = Math.round(f.base_fare * passengers);
                const disabled = f.status === 'CANCELLED' || f.available_seats <= 0;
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
                    <div style={{ minWidth: '180px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span className="badge badge-sky">{f.airline_name}</span>
                        <StatusBadge status={f.status} />
                      </div>
                      <div style={{ fontWeight: 800, fontSize: '16px', marginTop: '6px' }}>
                        {f.flight_number}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>
                        {f.aircraft_type} • Terminal {f.terminal} Gate {f.gate}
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

                    <div style={{ textAlign: 'right', minWidth: '150px' }}>
                      <div style={{ fontSize: '20px', fontWeight: 800, color: 'var(--pax-navy-900)' }}>
                        ${estTotal}
                      </div>
                      <div style={{ fontSize: '11px', color: 'var(--pax-muted)', marginBottom: '8px' }}>
                        {f.available_seats} seats left • Simulated fare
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

          {oagSchedules.length > 0 && (
            <div className="pax-card">
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '10px', flexWrap: 'wrap' }}>
                <Globe size={17} color="var(--pax-royal-600)" />
                <strong style={{ fontSize: '15px' }}>
                  Live External OAG Reference Schedules ({oagSchedules.length})
                </strong>
                <span className="badge badge-slate">Reference Only — Non-Bookable</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Flight</th>
                      <th>Route</th>
                      <th>Times</th>
                      <th>Stops</th>
                      <th>Feed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {oagSchedules.map((o) => (
                      <tr key={o.id}>
                        <td><strong>{o.flight_number}</strong> ({o.airline_code})</td>
                        <td>{o.origin_code} → {o.destination_code}</td>
                        <td>{formatTime(o.scheduled_departure)} → {formatTime(o.scheduled_arrival)}</td>
                        <td>{o.stops}</td>
                        <td><span className="badge badge-sky">{o.data_source || 'OAG_LIVE'}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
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
                <Luggage size={15} color="var(--pax-royal-600)" /> Add 1 Checked Baggage Tag (tracked in MongoDB)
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
            3. Review Itinerary & Confirm Simulated Reservation
          </h3>

          <div className="alert-banner alert-amber">
            <ShieldCheck size={18} style={{ flexShrink: 0 }} />
            <span>
              <strong>Simulated Reservation Notice:</strong> This hackathon reservation uses demo seat inventory. No payment is processed and no real commercial ticket is issued.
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
                  {selectedFlight.airline_name} • {selectedFlight.flight_number}
                </div>
                <div style={{ fontSize: '13px', color: 'var(--pax-muted)' }}>
                  {selectedFlight.origin_code} ({formatTime(selectedFlight.estimated_departure)}) →{' '}
                  {selectedFlight.destination_code} ({formatTime(selectedFlight.estimated_arrival)})
                </div>
              </div>
              <span className="badge badge-sky">Seat {selectedSeat}</span>
            </div>
            <div style={{ fontSize: '13px', borderTop: '1px solid var(--pax-border)', paddingTop: '10px' }}>
              Traveler: <strong>{travelerName}</strong> ({user.email}) • Baggage:{' '}
              <strong>{checkInBag ? '1 Checked Bag Included' : 'Carry-On Only'}</strong> • Estimated
              Demo Fare: <strong>${Math.round(selectedFlight.base_fare * passengers)}</strong>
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

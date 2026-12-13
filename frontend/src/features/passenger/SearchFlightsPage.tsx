import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle, Globe, Plane, Search } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatTime } from '../../utils/format';
import type { Airline, Flight, SeatItem } from '../../types';

export const SearchFlightsPage: React.FC<{
  onBooked: (bookingId: string) => Promise<void>;
}> = ({ onBooked }) => {
  const [airlines, setAirlines] = useState<Airline[]>([]);
  const [origin, setOrigin] = useState('TRV');
  const [destination, setDestination] = useState('DEL');
  const [airlineCode, setAirlineCode] = useState('');
  const [date, setDate] = useState('');
  const [bookable, setBookable] = useState<Flight[]>([]);
  const [oagSchedules, setOagSchedules] = useState<Flight[]>([]);
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(false);

  const [selectedFlight, setSelectedFlight] = useState<Flight | null>(null);
  const [seats, setSeats] = useState<SeatItem[]>([]);
  const [selectedSeat, setSelectedSeat] = useState('');
  const [checkInBag, setCheckInBag] = useState(true);
  const [bookingBusy, setBookingBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const runSearch = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchFlights({
        origin: origin || undefined,
        destination: destination || undefined,
        airline_code: airlineCode || undefined,
        date: date || undefined,
        include_oag: Boolean(origin && destination),
      });
      setBookable(res.bookable_flights);
      setOagSchedules(res.oag_external_schedules);
      setNotice(res.inventory_notice);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to search flights.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    api.getAirlines().then(setAirlines).catch(() => {});
    void runSearch();
  }, []);

  const chooseFlight = async (f: Flight) => {
    setSelectedFlight(f);
    setFeedback(null);
    setError(null);
    try {
      const seatList = await api.getFlightSeats(f.flight_number);
      setSeats(seatList);
      const firstOpen = seatList.find((s) => s.is_available);
      setSelectedSeat(firstOpen ? firstOpen.seat_number : '');
    } catch {
      setSeats([]);
    }
  };

  const confirmBooking = async () => {
    if (!selectedFlight) return;
    setBookingBusy(true);
    setError(null);
    try {
      const created = await api.createBooking({
        flight_ref: selectedFlight.flight_number,
        seat_number: selectedSeat || undefined,
        check_in_baggage: checkInBag,
      });
      setFeedback(
        `Simulated Booking Confirmed! PNR ${created.pnr} on ${created.airline_name} ${created.active_flight.flight_number} (Seat ${created.seat_number}).`
      );
      setSelectedFlight(null);
      await onBooked(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Booking failed.');
    } finally {
      setBookingBusy(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
          <Search size={20} color="var(--navy-900)" />
          <div>
            <h2 style={{ margin: 0, fontSize: '20px' }}>Search & Book Multi-Airline Flights</h2>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              {notice || 'Compare Air India, IndiGo, and Emirates demo inventory + OAG reference schedules'}
            </div>
          </div>
        </div>

        <div className="grid grid-4">
          <div>
            <label className="label">Origin Airport</label>
            <select className="select" value={origin} onChange={(e) => setOrigin(e.target.value)}>
              <option value="">Any Origin</option>
              {['TRV', 'BOM', 'BLR', 'DEL'].map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Destination Airport</label>
            <select
              className="select"
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
            >
              <option value="">Any Destination</option>
              {['DEL', 'DXB', 'BOM', 'BLR', 'TRV'].map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Airline</label>
            <select
              className="select"
              value={airlineCode}
              onChange={(e) => setAirlineCode(e.target.value)}
            >
              <option value="">All Participating Airlines</option>
              {airlines.map((a) => (
                <option key={a.id} value={a.code}>
                  {a.name} ({a.code})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Departure Date (Optional)</label>
            <div style={{ display: 'flex', gap: '8px' }}>
              <input
                className="input"
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
              />
              <button className="btn btn-primary" onClick={() => void runSearch()} disabled={loading}>
                Search
              </button>
            </div>
          </div>
        </div>

        {feedback && (
          <div className="alert-banner alert-sky" style={{ marginTop: '14px', marginBottom: 0 }}>
            <div>{feedback}</div>
            <button className="btn btn-primary" onClick={() => navigate('/passenger/trips')}>
              View My Trips
            </button>
          </div>
        )}
        {error && (
          <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>
            {error}
          </div>
        )}
      </div>

      {selectedFlight && (
        <div className="card" style={{ border: '2px solid var(--sky-500)' }}>
          <h3 style={{ margin: '0 0 8px' }}>
            Complete Simulated Booking — {selectedFlight.airline_name} {selectedFlight.flight_number} (
            {selectedFlight.origin_code} → {selectedFlight.destination_code})
          </h3>
          <div className="alert-banner alert-amber" style={{ marginBottom: '12px' }}>
            <strong>Simulated Booking Confirmation:</strong> Hackathon demo inventory mode (no real payment gateway charged). Transactional seat locking prevents double booking.
          </div>
          <div className="grid grid-3">
            <div>
              <label className="label">Select Available Seat</label>
              <select
                className="select"
                value={selectedSeat}
                onChange={(e) => setSelectedSeat(e.target.value)}
              >
                {seats
                  .filter((s) => s.is_available)
                  .map((s) => (
                    <option key={s.id} value={s.seat_number}>
                      {s.seat_number} — {s.cabin_class} ({s.seat_position})
                    </option>
                  ))}
              </select>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', paddingTop: '22px' }}>
              <input
                id="searchCheckBag"
                type="checkbox"
                checked={checkInBag}
                onChange={(e) => setCheckInBag(e.target.checked)}
              />
              <label htmlFor="searchCheckBag" style={{ fontSize: '14px' }}>
                Add Checked Baggage (MongoDB Atlas Tag)
              </label>
            </div>
            <div style={{ display: 'flex', alignItems: 'flex-end', gap: '8px', justifyContent: 'flex-end' }}>
              <button className="btn btn-outline" onClick={() => setSelectedFlight(null)}>
                Cancel
              </button>
              <button className="btn btn-primary" disabled={bookingBusy} onClick={() => void confirmBooking()}>
                <CheckCircle size={15} />
                {bookingBusy ? 'Confirming...' : `Confirm Booking (₹${selectedFlight.base_fare * 80})`}
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
          <Plane size={18} color="var(--navy-900)" />
          <h3 style={{ margin: 0, fontSize: '17px' }}>
            Available Bookable Flights ({bookable.length})
          </h3>
          <span className="badge badge-green">SIMULATED BOOKABLE INVENTORY</span>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Airline & Flight</th>
                <th>Route & Stops</th>
                <th>Timing</th>
                <th>Seats</th>
                <th>Fare</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {bookable.map((f) => (
                <tr key={f.id}>
                  <td>
                    <div style={{ fontWeight: 700 }}>
                      {f.flight_number} • {f.airline_name}
                    </div>
                    <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>{f.aircraft_type}</div>
                  </td>
                  <td>
                    {f.origin_code} → {f.destination_code} ({f.stops === 0 ? 'Nonstop' : `${f.stops} stop`})
                  </td>
                  <td>
                    {formatTime(f.estimated_departure)} → {formatTime(f.estimated_arrival)}
                  </td>
                  <td>{f.available_seats} / {f.total_seats}</td>
                  <td>${f.base_fare}</td>
                  <td><StatusBadge status={f.status} /></td>
                  <td>
                    <button
                      className="btn btn-primary"
                      style={{ padding: '6px 12px', fontSize: '12px' }}
                      disabled={f.status === 'CANCELLED' || f.available_seats <= 0}
                      onClick={() => void chooseFlight(f)}
                    >
                      Select Seat & Book
                    </button>
                  </td>
                </tr>
              ))}
              {bookable.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ textAlign: 'center', color: 'var(--slate-500)', padding: '20px' }}>
                    No matching bookable flights for those filters. Try clearing filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {oagSchedules.length > 0 && (
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <Globe size={18} color="var(--sky-600)" />
            <h3 style={{ margin: 0, fontSize: '17px' }}>
              External OAG Live Schedules & Connections ({oagSchedules.length})
            </h3>
            <span className="badge badge-sky">REFERENCE ONLY — NON-BOOKABLE</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Carrier / Flight</th>
                  <th>Route</th>
                  <th>Timing</th>
                  <th>Stops</th>
                  <th>Source</th>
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
    </div>
  );
};

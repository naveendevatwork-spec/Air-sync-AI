import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, RefreshCw, Sparkles } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDuration, formatTime } from '../../utils/format';
import type { AlternativeFlight, BookingDetail } from '../../types';

interface Props {
  booking: BookingDetail | null;
  onRebooked: () => Promise<void>;
}

export const RebookingPage: React.FC<Props> = ({ booking, onRebooked }) => {
  const [alternatives, setAlternatives] = useState<AlternativeFlight[]>([]);
  const [selectedSeats, setSelectedSeats] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [message, setMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const navigate = useNavigate();

  const isDisrupted =
    booking?.active_flight.status === 'DELAYED' ||
    booking?.active_flight.status === 'CANCELLED' ||
    booking?.booking_status === 'DISRUPTED';

  useEffect(() => {
    if (!booking || !isDisrupted) {
      setAlternatives([]);
      return;
    }
    setLoading(true);
    api
      .getAlternatives(booking.id)
      .then((list) => {
        setAlternatives(list);
        const defaults: Record<string, string> = {};
        list.forEach((a) => {
          if (a.available_seat_numbers.length > 0) {
            defaults[a.id] = a.available_seat_numbers[0];
          }
        });
        setSelectedSeats(defaults);
      })
      .catch((err) => {
        setMessage({
          type: 'error',
          text: err instanceof Error ? err.message : 'Unable to load alternatives',
        });
      })
      .finally(() => setLoading(false));
  }, [booking?.id, booking?.active_flight.id, isDisrupted]);

  if (!booking) {
    return <div className="card">No active booking available to rebook.</div>;
  }

  if (!isDisrupted) {
    return (
      <div className="card" style={{ color: 'var(--slate-600)', fontSize: '14px' }}>
        Recovery rebooking is only available when your flight is delayed or cancelled.
      </div>
    );
  }

  const handleConfirm = async (alt: AlternativeFlight) => {
    setSubmittingId(alt.id);
    setMessage(null);
    try {
      const res = await api.rebookBooking({
        booking_id: booking.id,
        target_flight_id: alt.id,
        seat_number: selectedSeats[alt.id],
        reason: `Passenger selected ${alt.flight_number} via Self-Service Rebooking`,
      });
      await onRebooked();
      setMessage({
        type: 'success',
        text: `Rebooked onto ${alt.flight_number} (Seat ${res.booking.seat_number}). Confirmation: ${res.legacy_sync.confirmation_code}`,
      });
    } catch (err) {
      setMessage({
        type: 'error',
        text: err instanceof Error ? err.message : 'Rebooking failed',
      });
    } finally {
      setSubmittingId(null);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '12px',
          }}
        >
          <div>
            <h2 style={{ margin: '0 0 4px', fontSize: '20px' }}>
              Alternative Flight Search & One-Tap Rebooking
            </h2>
            <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>
              Current Booking: PNR <span className="mono">{booking.pnr}</span> • Flight{' '}
              <strong>{booking.active_flight.flight_number}</strong> (
              {booking.active_flight.origin_code} → {booking.active_flight.destination_code}) •
              Seat {booking.seat_number}
            </div>
          </div>
          <StatusBadge status={booking.active_flight.status} />
        </div>
      </div>

      {message && (
        <div className={`alert-banner ${message.type === 'success' ? 'alert-sky' : 'alert-red'}`}>
          <div>{message.text}</div>
          {message.type === 'success' && (
            <button
              className="btn btn-primary"
              onClick={() => navigate(`/passenger/trips/${booking.id}?tab=boarding`)}
            >
              View Updated Boarding Pass
            </button>
          )}
        </div>
      )}

      {loading ? (
        <div className="card">Searching live seat inventory across partner flights...</div>
      ) : alternatives.length === 0 ? (
        <div className="card">
          No alternative flights with open seats were found on this route right now.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          {alternatives.map((alt, idx) => (
            <div
              key={alt.id}
              className="card"
              style={{
                borderColor: idx === 0 ? 'var(--sky-500)' : 'var(--slate-200)',
                borderWidth: idx === 0 ? '2px' : '1px',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '16px',
                }}
              >
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                    <span style={{ fontSize: '18px', fontWeight: 700 }}>{alt.flight_number}</span>
                    <span style={{ fontSize: '13px', color: 'var(--slate-500)' }}>
                      {alt.airline_name} • {alt.aircraft_type}
                    </span>
                    {idx === 0 && (
                      <span className="badge badge-sky">
                        <Sparkles size={12} /> Best Match ({alt.suitability_score}/100)
                      </span>
                    )}
                    <span className={`badge ${alt.is_live_external ? 'badge-green' : 'badge-slate'}`}>
                      {alt.is_live_external
                        ? alt.data_source === 'OAG_CONNECTIONS'
                          ? 'OAG Live Connections'
                          : 'OAG Live Flight Info'
                        : 'Synthetic Demo'}
                    </span>
                    <StatusBadge status={alt.status} />
                  </div>

                  <div style={{ marginTop: '10px', display: 'flex', gap: '24px', flexWrap: 'wrap' }}>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>DEPART</div>
                      <div style={{ fontWeight: 700 }}>{formatTime(alt.estimated_departure)}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>ARRIVE</div>
                      <div style={{ fontWeight: 700 }}>{formatTime(alt.estimated_arrival)}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>DURATION</div>
                      <div style={{ fontWeight: 600 }}>{formatDuration(alt.duration_minutes)}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>STOPS</div>
                      <div style={{ fontWeight: 600 }}>{alt.stops === 0 ? 'Nonstop' : `${alt.stops} Stop`}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>SEATS OPEN</div>
                      <div style={{ fontWeight: 600 }}>{alt.available_seats}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>FARE DIFF</div>
                      <div style={{ fontWeight: 700, color: 'var(--emerald-600)' }}>
                        {alt.fare_difference === 0 ? 'Waived (₹0)' : `₹${alt.fare_difference}`}
                      </div>
                    </div>
                  </div>

                  <div style={{ fontSize: '12px', color: 'var(--slate-500)', marginTop: '10px' }}>
                    {alt.recommendation_reason}
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                  <div>
                    <label className="label" style={{ marginBottom: '4px' }}>
                      Select Seat
                    </label>
                    <select
                      className="select"
                      style={{ width: '110px' }}
                      value={selectedSeats[alt.id] || ''}
                      onChange={(e) =>
                        setSelectedSeats((prev) => ({ ...prev, [alt.id]: e.target.value }))
                      }
                    >
                      {alt.available_seat_numbers.map((s) => (
                        <option key={s} value={s}>
                          {s}
                        </option>
                      ))}
                    </select>
                  </div>
                  <button
                    className="btn btn-primary"
                    style={{ marginTop: '18px' }}
                    disabled={submittingId !== null}
                    onClick={() => handleConfirm(alt)}
                  >
                    {submittingId === alt.id ? (
                      <>
                        <RefreshCw size={15} /> Rebooking...
                      </>
                    ) : (
                      <>
                        <CheckCircle2 size={15} /> Confirm Rebooking
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

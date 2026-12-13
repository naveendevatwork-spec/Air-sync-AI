import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bot, CheckCircle, Sparkles, XCircle } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatTime } from '../../utils/format';
import type { BookingDetail, RecoveryOffer } from '../../types';

export const DisruptionRecoveryPage: React.FC<{
  booking: BookingDetail | null;
  refreshKey: number;
  onUpdated: () => Promise<void>;
}> = ({ booking, refreshKey, onUpdated }) => {
  const [offers, setOffers] = useState<RecoveryOffer[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const all = await api.getRecoveryOffers();
      setOffers(booking ? all.filter((o) => o.booking_id === booking.id) : all);
    } catch {
      setOffers([]);
    }
  };

  useEffect(() => {
    void load();
  }, [booking?.id, refreshKey]);

  const respond = async (offer: RecoveryOffer, decision: 'ACCEPT' | 'DECLINE') => {
    setBusyId(offer.id);
    setFeedback(null);
    setError(null);
    try {
      const res = await api.respondRecoveryOffer(offer.id, { decision });
      if (res.decision === 'ACCEPTED') {
        setFeedback(
          `Confirmed ${offer.strategy} recovery rebooking to ${offer.target_flight_number}! Boarding pass & baggage transfer updated.`
        );
      } else {
        setFeedback(`Declined ${offer.strategy} recovery offer (${offer.target_flight_number}).`);
      }
      await load();
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to process recovery choice.');
    } finally {
      setBusyId(null);
    }
  };

  const pendingOffers = offers.filter((o) => o.status === 'PENDING');

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card-navy">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px', opacity: 0.85 }}>
              <Sparkles size={15} /> SMART PASSENGER RECOVERY HUB
            </div>
            <h2 style={{ margin: '4px 0', fontSize: '22px' }}>
              Disruption Recovery & Compensation Options
            </h2>
            <div style={{ fontSize: '13px', opacity: 0.85 }}>
              {booking
                ? `Active Trip: PNR ${booking.pnr} • ${booking.airline_name} ${booking.active_flight.flight_number} (${booking.active_flight.status})`
                : 'Select or book a trip to view recovery options.'}
            </div>
          </div>

          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            <Link to="/passenger/assist" className="btn pax-btn-violet">
              <Bot size={15} /> Open AI Travel Assist
            </Link>
          </div>
        </div>
      </div>

      {feedback && <div className="alert-banner alert-sky">{feedback}</div>}
      {error && <div className="alert-banner alert-red">{error}</div>}

      <div className="card">
        <h3 style={{ margin: '0 0 12px', fontSize: '18px' }}>
          Curated Smart Recovery Options ({pendingOffers.length} Pending)
        </h3>
        {offers.length === 0 ? (
          <div style={{ fontSize: '14px', color: 'var(--slate-500)' }}>
            No automated recovery offers are pending for this booking yet. If your flight is delayed or cancelled, airline operations or the AI Assistant can generate recovery options here.
          </div>
        ) : (
          <div className="grid grid-3">
            {offers.map((offer) => (
              <div
                key={offer.id}
                className="card"
                style={{
                  border: offer.status === 'PENDING' ? '2px solid var(--sky-500)' : '1px solid var(--slate-200)',
                  background: offer.status === 'ACCEPTED' ? '#f0fdf4' : '#fff',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                  <span className="badge badge-sky">{offer.strategy}</span>
                  <StatusBadge status={offer.status} />
                </div>

                <h4 style={{ margin: '4px 0', fontSize: '18px' }}>
                  {offer.target_flight_number} • {offer.target_airline_name}
                </h4>
                <div style={{ fontSize: '13px', color: 'var(--slate-600)' }}>
                  {formatTime(offer.departure_time)} → {formatTime(offer.arrival_time)} ({offer.duration_minutes}m)
                </div>
                <div style={{ fontSize: '12px', color: 'var(--slate-500)', marginTop: '4px' }}>
                  {offer.connection_details} • {offer.seats_available} seats open
                </div>

                <div style={{ marginTop: '10px', fontSize: '13px' }}>
                  <div><strong>Suitability:</strong> {offer.suitability_score}/100</div>
                  <div><strong>Recovery Cost:</strong> ₹{offer.recovery_cost}</div>
                  <div>
                    <strong>Vouchers:</strong>{' '}
                    {offer.included_vouchers.length > 0 ? offer.included_vouchers.join(', ') : 'Standard Policy'}
                  </div>
                </div>

                <p style={{ fontSize: '12px', color: 'var(--slate-600)', marginTop: '10px' }}>
                  {offer.recommendation_reason}
                </p>

                {offer.status === 'PENDING' && (
                  <div style={{ display: 'flex', gap: '8px', marginTop: '12px' }}>
                    <button
                      className="btn btn-primary"
                      style={{ flex: 1 }}
                      disabled={busyId === offer.id}
                      onClick={() => void respond(offer, 'ACCEPT')}
                    >
                      <CheckCircle size={14} /> Accept & Rebook
                    </button>
                    <button
                      className="btn btn-outline"
                      disabled={busyId === offer.id}
                      onClick={() => void respond(offer, 'DECLINE')}
                    >
                      <XCircle size={14} />
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

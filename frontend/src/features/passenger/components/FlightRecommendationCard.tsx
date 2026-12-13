import React from 'react';
import { AlertTriangle, ArrowRight, Clock, Plane, Sparkles } from 'lucide-react';
import type { AlternativeFlightCard } from '../../../types';
import { StatusBadge } from '../../../components/StatusBadge';

interface Props {
  flightStatus?: Record<string, any> | null;
  disruptionSummary?: Record<string, any> | null;
  alternatives: AlternativeFlightCard[];
  onSelectAlternative?: (flightNumber: string) => void;
  disableActions?: boolean;
}

const fmtClock = (iso?: string | null): string => {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16) || iso;
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

export const FlightRecommendationCard: React.FC<Props> = ({
  flightStatus,
  disruptionSummary,
  alternatives,
  onSelectAlternative,
  disableActions = false,
}) => {
  const showDisruptionBanner =
    flightStatus &&
    (flightStatus.status === 'DELAYED' ||
      flightStatus.status === 'CANCELLED' ||
      (disruptionSummary && ['HIGH', 'CRITICAL', 'MODERATE'].includes(disruptionSummary.severity)));

  const uniqueAlternatives = React.useMemo(() => {
    const map = new Map<string, AlternativeFlightCard>();
    for (const alt of alternatives) {
      const existing = map.get(alt.flight_number);
      if (!existing || (existing.source === 'oag_live' && alt.source === 'airline_inventory')) {
        map.set(alt.flight_number, alt);
      }
    }
    return Array.from(map.values());
  }, [alternatives]);

  if (!showDisruptionBanner && uniqueAlternatives.length === 0) return null;

  return (
    <div className="assist-section-box">
      {showDisruptionBanner && flightStatus && (
        <div className="rec-disrupted-card">
          <div className="rec-disrupted-top">
            <div className="rec-disrupted-title">
              <AlertTriangle size={15} />
              <strong>
                Current Flight {flightStatus.flight_number} ({flightStatus.origin_code} →{' '}
                {flightStatus.destination_code})
              </strong>
            </div>
            <StatusBadge status={flightStatus.status} />
          </div>
          <div className="rec-disrupted-meta">
            {Number(flightStatus.delay_minutes) > 0 && (
              <span>
                <Clock size={12} /> +{flightStatus.delay_minutes} min delay
              </span>
            )}
            {flightStatus.terminal && <span>Terminal {flightStatus.terminal}</span>}
            {flightStatus.gate && <span>Gate {flightStatus.gate}</span>}
            {flightStatus.disruption_reason && <span>{flightStatus.disruption_reason}</span>}
          </div>
        </div>
      )}

      {uniqueAlternatives.length > 0 && (
        <>
          <div className="assist-section-head">
            <Plane size={15} style={{ color: '#2563eb' }} />
            <span>Alternative Flight Options</span>
          </div>
          <div className="assist-alt-grid">
            {uniqueAlternatives.map((alt) => (
              <div
                key={`${alt.source}-${alt.flight_number}`}
                className={`assist-alt-card ${alt.is_recommended ? 'recommended' : ''}`}
              >
                <div className="assist-alt-top">
                  <div>
                    <div className="assist-alt-flight">
                      <strong>{alt.flight_number}</strong>
                      <span>{alt.airline_name}</span>
                    </div>
                    <div className="assist-alt-route">
                      <span>{alt.origin}</span>
                      <ArrowRight size={12} />
                      <span>{alt.destination}</span>
                      <span className="assist-dot">&bull;</span>
                      <span>{alt.stops === 0 ? 'Nonstop' : `${alt.stops} stop`}</span>
                    </div>
                  </div>
                  <div className="assist-alt-badges">
                    {alt.is_recommended && (
                      <span className="assist-badge-rec">
                        <Sparkles size={10} /> {alt.recommendation_tier || 'Recommended'}
                      </span>
                    )}
                    <span className={`assist-badge-src ${alt.source}`}>
                      {alt.source === 'oag_live' ? 'OAG Live Schedule' : 'Bookable Inventory'}
                    </span>
                  </div>
                </div>

                <div className="assist-alt-meta">
                  <span>
                    Departs <strong>{fmtClock(alt.scheduled_departure)}</strong> &rarr;{' '}
                    <strong>{fmtClock(alt.scheduled_arrival)}</strong>
                  </span>
                  {typeof alt.available_seats === 'number' && (
                    <span className="assist-seat-pill">{alt.available_seats} seats open</span>
                  )}
                  {alt.connection_risk && (
                    <span className="assist-risk-pill">Conn. risk: {alt.connection_risk}</span>
                  )}
                </div>

                {alt.notes && <div className="assist-alt-notes">{alt.notes}</div>}

                {alt.is_bookable && onSelectAlternative && (
                  <button
                    type="button"
                    className="pax-btn-primary assist-alt-btn"
                    disabled={disableActions}
                    onClick={() => onSelectAlternative(alt.flight_number)}
                  >
                    Select {alt.flight_number} for Rebooking
                  </button>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
};

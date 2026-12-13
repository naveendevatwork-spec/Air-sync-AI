import React from 'react';
import { ArrowRight, Clock, MapPin, Plane } from 'lucide-react';
import { StatusBadge } from '../../../components/StatusBadge';

interface Props {
  flightStatus?: Record<string, any> | null;
  bookingContext?: Record<string, any> | null;
}

const fmtClock = (iso?: string | null): string => {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16) || iso;
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

export const FlightStatusCard: React.FC<Props> = ({ flightStatus, bookingContext }) => {
  if (!flightStatus && !bookingContext) return null;

  const flightNumber = flightStatus?.flight_number || 'Flight';
  const airlineName = flightStatus?.airline_name || bookingContext?.airline_name || 'Airline';
  const origin = flightStatus?.origin_code || '';
  const dest = flightStatus?.destination_code || '';
  const delayMins = Number(flightStatus?.delay_minutes || 0);
  const sourceLabel =
    flightStatus?.is_live_external ? 'OAG Live Schedule' : 'Verified Airline Record';

  return (
    <div className="pax-status-card">
      <div className="pax-status-card-top">
        <div className="pax-status-airline">
          <span className="pax-status-icon">
            <Plane size={15} />
          </span>
          <div>
            <div className="pax-status-flight">
              <strong>{flightNumber}</strong>
              <span>{airlineName}</span>
              {bookingContext?.pnr && (
                <span className="pax-status-pnr">PNR {bookingContext.pnr}</span>
              )}
            </div>
            {origin && dest && (
              <div className="pax-status-route">
                <span>
                  {flightStatus?.origin_city ? `${flightStatus.origin_city} (${origin})` : origin}
                </span>
                <ArrowRight size={12} />
                <span>
                  {flightStatus?.destination_city
                    ? `${flightStatus.destination_city} (${dest})`
                    : dest}
                </span>
              </div>
            )}
          </div>
        </div>

        <div className="pax-status-badges">
          {flightStatus?.status && <StatusBadge status={flightStatus.status} />}
          <span className="pax-status-src">{sourceLabel}</span>
        </div>
      </div>

      <div className="pax-status-grid">
        <div className="pax-status-cell">
          <span className="pax-status-lbl">Scheduled</span>
          <strong>
            {fmtClock(flightStatus?.scheduled_departure)} &rarr;{' '}
            {fmtClock(flightStatus?.scheduled_arrival)}
          </strong>
        </div>
        <div className="pax-status-cell">
          <span className="pax-status-lbl">Updated Estimate</span>
          <strong>
            {fmtClock(flightStatus?.estimated_departure)} &rarr;{' '}
            {fmtClock(flightStatus?.estimated_arrival)}
          </strong>
        </div>
        <div className="pax-status-cell">
          <span className="pax-status-lbl">
            <MapPin size={11} /> Terminal &amp; Gate
          </span>
          <strong>
            T{flightStatus?.terminal || '—'} / Gate {flightStatus?.gate || '—'}
          </strong>
        </div>
        <div className="pax-status-cell">
          <span className="pax-status-lbl">
            <Clock size={11} /> Delay / Seat
          </span>
          <strong>
            {delayMins > 0 ? `+${delayMins} min delay` : 'On Schedule'}
            {bookingContext?.seat_number ? ` • Seat ${bookingContext.seat_number}` : ''}
          </strong>
        </div>
      </div>
    </div>
  );
};

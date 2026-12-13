import React from 'react';
import { Luggage } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { BaggageRecord } from '../../types';

const STAGES = [
  'NOT_RECEIVED',
  'CHECKED_IN',
  'LOADED',
  'IN_TRANSIT',
  'ARRIVED',
  'AVAILABLE_FOR_COLLECTION',
];

const EXCEPTION_STAGES = new Set(['EXCEPTION', 'DELAYED', 'MISROUTED', 'MISSING']);

export const BaggageTrackerPage: React.FC<{
  baggage: BaggageRecord | null;
  error?: string | null;
}> = ({ baggage, error }) => {
  if (error) {
    return (
      <div className="alert-banner alert-red">
        <div>
          <strong>Baggage Tracking Unavailable:</strong> {error}
        </div>
      </div>
    );
  }
  if (!baggage) {
    return <div className="card">No checked baggage record found for your active booking.</div>;
  }

  const normalizedStage =
    baggage.current_stage === 'CAROUSEL'
      ? 'AVAILABLE_FOR_COLLECTION'
      : baggage.current_stage === 'TRANSFER'
        ? 'IN_TRANSIT'
        : baggage.current_stage === 'SECURITY_SCREENING'
          ? 'CHECKED_IN'
          : baggage.current_stage;
  const currentIdx = STAGES.indexOf(normalizedStage);
  const isException = EXCEPTION_STAGES.has(baggage.current_stage);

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
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <Luggage size={24} color="var(--navy-900)" />
            <div>
              <h2 style={{ margin: 0, fontSize: '20px' }}>
                Live Baggage Tracker • <span className="mono">{baggage.baggage_tag}</span>
              </h2>
              <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>
                Flight {baggage.associated_flight} • PNR <span className="mono">{baggage.pnr}</span> •{' '}
                {baggage.current_location}
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <StatusBadge status={baggage.current_stage} />
          </div>
        </div>

        <div className="baggage-steps">
          {STAGES.map((stage, idx) => {
            const isCurrent = !isException && normalizedStage === stage;
            const isDone = !isException && currentIdx > idx;
            const cls = isCurrent ? 'current' : isDone ? 'done' : '';
            return (
              <div key={stage} className={`baggage-step ${cls}`}>
                <div>{stage.replaceAll('_', ' ')}</div>
              </div>
            );
          })}
        </div>

        {isException && (
          <div className="alert-banner alert-red" style={{ marginBottom: 0 }}>
            Baggage status flagged as {baggage.current_stage.replaceAll('_', ' ')} by Airline
            Operations. Review the latest scan location below or contact the Baggage Desk.
          </div>
        )}
      </div>

      <div className="card">
        <h3 style={{ margin: '0 0 14px', fontSize: '16px' }}>
          Baggage Scan Event Timeline ({baggage.events.length})
        </h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Stage</th>
                <th>Location</th>
                <th>Flight</th>
                <th>Scanner</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>
              {[...baggage.events].reverse().map((ev) => (
                <tr key={ev.id}>
                  <td style={{ whiteSpace: 'nowrap' }}>{formatDateTime(ev.timestamp)}</td>
                  <td>
                    <StatusBadge status={ev.stage} />
                  </td>
                  <td>
                    {ev.location}
                    {(ev.airport_code || ev.terminal) && (
                      <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                        {[ev.airport_code, ev.terminal].filter(Boolean).join(' • ')}
                      </div>
                    )}
                  </td>
                  <td>
                    <strong>{ev.flight_number}</strong>
                    {ev.transfer_flight_number ? ` → ${ev.transfer_flight_number}` : ''}
                  </td>
                  <td className="mono" style={{ fontSize: '12px' }}>
                    {ev.scanner_id}
                  </td>
                  <td>{ev.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

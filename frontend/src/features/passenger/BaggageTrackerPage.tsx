import React from 'react';
import { Luggage } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { BaggageRecord } from '../../types';

const STAGES = [
  'CHECKED_IN',
  'SECURITY_SCREENING',
  'LOADED',
  'IN_TRANSIT',
  'TRANSFER',
  'ARRIVED',
  'CAROUSEL',
];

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

  const currentIdx = STAGES.indexOf(baggage.current_stage);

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
            {baggage.is_simulated !== false && (
              <span className="badge badge-amber">SIMULATED SCAN TELEMETRY</span>
            )}
            <StatusBadge status={baggage.current_stage} />
            <StatusBadge status={baggage.transfer_status} />
          </div>
        </div>

        <div className="baggage-steps">
          {STAGES.map((stage, idx) => {
            const isCurrent = baggage.current_stage === stage;
            const isDone = currentIdx > idx;
            const cls =
              baggage.current_stage === 'EXCEPTION' && idx === currentIdx
                ? 'exception'
                : isCurrent
                  ? 'current'
                  : isDone
                    ? 'done'
                    : '';
            return (
              <div key={stage} className={`baggage-step ${cls}`}>
                <div>{stage.replaceAll('_', ' ')}</div>
              </div>
            );
          })}
        </div>

        {baggage.current_stage === 'EXCEPTION' && (
          <div className="alert-banner alert-red" style={{ marginBottom: 0 }}>
            Baggage exception flagged by Ground Operations. Check the scan log below for recovery
            routing details.
          </div>
        )}
      </div>

      <div className="card">
        <h3 style={{ margin: '0 0 14px', fontSize: '16px' }}>
          MongoDB Baggage Scan Event Timeline ({baggage.events.length})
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
                  <td>{ev.location}</td>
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

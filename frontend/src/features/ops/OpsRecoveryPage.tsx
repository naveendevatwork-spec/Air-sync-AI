import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { RecoveryOffer } from '../../types';

export const OpsRecoveryPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [offers, setOffers] = useState<RecoveryOffer[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .opsRecovery()
      .then(setOffers)
      .catch((err) =>
        setError(err instanceof Error ? err.message : 'Unable to load recovery workflow records.')
      );
  }, [refreshKey]);

  const pendingCount = offers.filter((o) => o.status === 'PENDING').length;
  const acceptedCount = offers.filter((o) => o.status === 'ACCEPTED').length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <RefreshCw size={20} color="var(--navy-900)" />
            <div>
              <h2 style={{ margin: 0, fontSize: '20px' }}>Rebooking & Smart Recovery Tracker</h2>
              <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                Monitor multi-strategy offers (FASTEST / BALANCED / FLEXIBLE) and passenger rebooking responses
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '10px' }}>
            <span className="badge badge-amber">Pending Offers: {pendingCount}</span>
            <span className="badge badge-green">Accepted Rebookings: {acceptedCount}</span>
          </div>
        </div>
      </div>

      {error && <div className="alert-banner alert-red">{error}</div>}

      <div className="card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>PNR / Passenger</th>
                <th>Strategy</th>
                <th>Proposed Option</th>
                <th>Vouchers / Cost</th>
                <th>Score</th>
                <th>Offer Status</th>
                <th>Created / Responded</th>
              </tr>
            </thead>
            <tbody>
              {offers.map((o) => (
                <tr key={o.id}>
                  <td>
                    <div className="mono"><strong>{o.pnr || o.booking_id}</strong></div>
                    <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                      {o.passenger_name || 'Passenger'}
                    </div>
                  </td>
                  <td>
                    <span className="badge badge-sky">{o.strategy}</span>
                  </td>
                  <td>
                    <strong>{o.target_flight_number}</strong> ({o.target_airline_code})
                    <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                      {o.connection_details} • {o.seats_available} seats
                    </div>
                  </td>
                  <td>
                    <div>₹{o.recovery_cost}</div>
                    <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                      {o.included_vouchers.length > 0 ? o.included_vouchers.join(', ') : 'None'}
                    </div>
                  </td>
                  <td>{o.suitability_score}/100</td>
                  <td>
                    <StatusBadge status={o.status} />
                  </td>
                  <td style={{ fontSize: '12px' }}>
                    <div>{formatDateTime(o.created_at)}</div>
                    {o.responded_at && (
                      <div style={{ color: 'var(--slate-500)' }}>
                        Resp: {formatDateTime(o.responded_at)}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
              {offers.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ textAlign: 'center', color: 'var(--slate-500)', padding: '20px' }}>
                    No recovery offers have been triggered for this airline yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

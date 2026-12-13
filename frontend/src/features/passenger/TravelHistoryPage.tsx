import React from 'react';
import { History } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { BaggageRecord, BookingDetail } from '../../types';

export const TravelHistoryPage: React.FC<{
  booking: BookingDetail | null;
  baggage: BaggageRecord | null;
}> = ({ booking, baggage }) => {
  if (!booking) return <div className="card">No travel history available.</div>;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '14px' }}>
          <History size={20} color="var(--navy-900)" />
          <h2 style={{ margin: 0, fontSize: '20px' }}>Rebooking & Legacy Sync History</h2>
        </div>
        {booking.rebooking_history.length === 0 ? (
          <p style={{ color: 'var(--slate-500)', margin: 0 }}>
            No rebooking transactions have occurred yet for PNR{' '}
            <span className="mono">{booking.pnr}</span>.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Flight Change</th>
                  <th>Seat Change</th>
                  <th>Initiated By</th>
                  <th>Legacy SOAP Conf</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {booking.rebooking_history.map((item) => (
                  <tr key={item.id}>
                    <td>{formatDateTime(item.created_at)}</td>
                    <td>
                      <strong>
                        {item.from_flight_number} → {item.to_flight_number}
                      </strong>
                    </td>
                    <td>
                      {item.from_seat} → {item.to_seat}
                    </td>
                    <td>{item.initiated_by}</td>
                    <td className="mono">{item.legacy_confirmation_code}</td>
                    <td>
                      <StatusBadge status={item.legacy_sync_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h3 style={{ margin: '0 0 12px', fontSize: '16px' }}>Vouchers History</h3>
          {booking.vouchers.length === 0 ? (
            <p style={{ color: 'var(--slate-500)', margin: 0 }}>No vouchers issued.</p>
          ) : (
            <ul style={{ margin: 0, paddingLeft: '18px', display: 'grid', gap: '8px' }}>
              {booking.vouchers.map((v) => (
                <li key={v.id}>
                  <span className="mono">{v.voucher_code}</span> — {v.voucher_type} ({v.currency}{' '}
                  {v.amount}) <StatusBadge status={v.status} />
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card">
          <h3 style={{ margin: '0 0 12px', fontSize: '16px' }}>Baggage Events Summary</h3>
          {baggage ? (
            <ul style={{ margin: 0, paddingLeft: '18px', display: 'grid', gap: '8px' }}>
              {baggage.events.map((e) => (
                <li key={e.id}>
                  <strong>{e.stage}</strong> at {e.location} ({formatDateTime(e.timestamp)})
                </li>
              ))}
            </ul>
          ) : (
            <p style={{ color: 'var(--slate-500)', margin: 0 }}>No baggage events.</p>
          )}
        </div>
      </div>
    </div>
  );
};

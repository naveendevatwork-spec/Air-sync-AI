import React, { useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { Ticket } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { BookingDetail } from '../../types';

interface Props {
  booking: BookingDetail | null;
  onUpdated: () => Promise<void>;
}

export const VoucherWalletPage: React.FC<Props> = ({ booking, onUpdated }) => {
  const [issuing, setIssuing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!booking) return <div className="card">No active booking loaded.</div>;

  const elig = booking.voucher_eligibility;

  const handleIssue = async (vtype: 'MEAL' | 'HOTEL' | 'LOUNGE') => {
    setIssuing(vtype);
    setError(null);
    try {
      await api.issueVoucher(booking.id, vtype);
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to issue voucher');
    } finally {
      setIssuing(null);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <h2 style={{ margin: '0 0 6px', fontSize: '20px' }}>Digital Voucher Wallet</h2>
            <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>{elig.reason}</div>
          </div>

          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            {elig.eligible_types.map((t) => {
              const alreadyIssued = booking.vouchers.some((v) => v.voucher_type === t);
              return (
                <button
                  key={t}
                  className="btn btn-primary"
                  disabled={alreadyIssued || issuing !== null}
                  onClick={() => handleIssue(t as 'MEAL' | 'HOTEL' | 'LOUNGE')}
                >
                  <Ticket size={15} />
                  {alreadyIssued ? `${t} Claimed` : issuing === t ? 'Issuing...' : `Claim ${t} Voucher`}
                </button>
              );
            })}
          </div>
        </div>
        {error && (
          <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>
            {error}
          </div>
        )}
      </div>

      {booking.vouchers.length === 0 ? (
        <div className="card" style={{ color: 'var(--slate-500)' }}>
          No vouchers issued yet for PNR <span className="mono">{booking.pnr}</span>.
        </div>
      ) : (
        <div className="grid grid-2">
          {booking.vouchers.map((v) => (
            <div key={v.id} className="card" style={{ display: 'flex', gap: '18px', alignItems: 'center' }}>
              <div
                style={{
                  padding: '10px',
                  background: 'var(--slate-50)',
                  borderRadius: '12px',
                  border: '1px solid var(--slate-200)',
                }}
              >
                <QRCodeSVG value={v.qr_payload} size={112} />
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="badge badge-sky">{v.voucher_type}</span>
                  <StatusBadge status={v.status} />
                </div>
                <h3 style={{ margin: '8px 0 4px', fontSize: '20px' }}>
                  {v.currency} {v.amount.toFixed(0)}
                </h3>
                <div className="mono" style={{ fontSize: '12px', fontWeight: 600 }}>
                  {v.voucher_code}
                </div>
                <div style={{ fontSize: '12px', color: 'var(--slate-500)', marginTop: '6px' }}>
                  {v.description}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)', marginTop: '8px' }}>
                  Issued: {formatDateTime(v.issued_at)} • Expires: {formatDateTime(v.expires_at)}
                </div>
                {v.redeemed_at && (
                  <div style={{ fontSize: '11px', color: 'var(--emerald-600)', marginTop: '4px' }}>
                    Redeemed at {v.merchant_location} ({formatDateTime(v.redeemed_at)})
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

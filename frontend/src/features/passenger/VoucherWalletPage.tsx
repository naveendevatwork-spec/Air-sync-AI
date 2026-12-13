import React, { useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { CheckCircle2, Hotel, Sparkles, Ticket, Utensils } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { BookingDetail } from '../../types';

interface Props {
  booking: BookingDetail | null;
  onUpdated: () => Promise<void>;
}

const VOUCHER_LABEL: Record<string, string> = {
  MEAL: 'Food & Dining QR Voucher',
  HOTEL: 'Hotel Stay QR Voucher',
  LOUNGE: 'Airport Lounge QR Pass',
};

export const VoucherWalletPage: React.FC<Props> = ({ booking, onUpdated }) => {
  const [issuing, setIssuing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!booking) return <div className="card">No active booking loaded.</div>;

  const elig = booking.voucher_eligibility;
  const f = booking.active_flight;
  const isDisrupted =
    f.status === 'DELAYED' || f.status === 'CANCELLED' || booking.booking_status === 'DISRUPTED';
  const crossedTwoHours =
    f.status === 'CANCELLED' || (f.status === 'DELAYED' && f.delay_minutes >= 120);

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
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <h2 style={{ margin: 0, fontSize: '20px' }}>QR-Code Food &amp; Hotel Vouchers</h2>
              {crossedTwoHours && (
                <span className="badge badge-green" style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                  <CheckCircle2 size={12} /> 2h+ Delay Auto-Unlocked
                </span>
              )}
            </div>
            <div style={{ fontSize: '13px', color: 'var(--slate-500)', marginTop: '6px' }}>
              {elig.reason}
            </div>
          </div>

          {isDisrupted && elig.eligible_types.length > 0 && (
            <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
              {elig.eligible_types.map((t) => {
                const alreadyIssued = booking.vouchers.some((v) => v.voucher_type === t);
                return (
                  <button
                    key={t}
                    className="btn btn-primary"
                    disabled={alreadyIssued || issuing !== null}
                    onClick={() => void handleIssue(t as 'MEAL' | 'HOTEL' | 'LOUNGE')}
                  >
                    <Ticket size={15} />
                    {alreadyIssued
                      ? `${t === 'MEAL' ? 'Food' : t} Unlocked`
                      : issuing === t
                        ? 'Unlocking...'
                        : `Unlock ${t === 'MEAL' ? 'Food' : t} QR`}
                  </button>
                );
              })}
            </div>
          )}
        </div>
        {error && (
          <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>
            {error}
          </div>
        )}
      </div>

      {booking.vouchers.length === 0 ? (
        <div className="card" style={{ color: 'var(--slate-500)', fontSize: '14px' }}>
          {crossedTwoHours
            ? 'Your disruption qualifies for QR-code food and hotel vouchers. Refresh or click Unlock above.'
            : 'Food and hotel QR-code vouchers unlock automatically whenever a flight delay crosses 2 hours (120 minutes) or if the flight is cancelled.'}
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
                  textAlign: 'center',
                }}
              >
                <QRCodeSVG value={v.qr_payload} size={112} />
                <div style={{ fontSize: '10px', color: 'var(--slate-500)', marginTop: '4px', fontWeight: 600 }}>
                  Scan to Redeem
                </div>
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '6px' }}>
                  <span className="badge badge-sky" style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                    {v.voucher_type === 'MEAL' ? (
                      <Utensils size={12} />
                    ) : v.voucher_type === 'HOTEL' ? (
                      <Hotel size={12} />
                    ) : (
                      <Sparkles size={12} />
                    )}
                    {VOUCHER_LABEL[v.voucher_type] || v.voucher_type}
                  </span>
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

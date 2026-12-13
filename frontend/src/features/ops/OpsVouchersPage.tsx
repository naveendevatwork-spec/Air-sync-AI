import React, { useEffect, useState } from 'react';
import { CheckCircle, PlusCircle, Ticket } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { StaffAffectedPassenger, Voucher } from '../../types';

export const OpsVouchersPage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const [vouchers, setVouchers] = useState<Voucher[]>([]);
  const [bookings, setBookings] = useState<StaffAffectedPassenger[]>([]);
  const [issueBookingId, setIssueBookingId] = useState('');
  const [issueType, setIssueType] = useState<'MEAL' | 'HOTEL' | 'LOUNGE'>('MEAL');
  const [query, setQuery] = useState('');
  const [merchant, setMerchant] = useState('Terminal 1 Food Court - Recovery Counter');
  const [message, setMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const load = async (q?: string) => {
    const [vList, bList] = await Promise.all([api.opsVouchers(q), api.opsBookings()]);
    setVouchers(vList);
    const elig = bList.filter((b) => b.voucher_eligible);
    setBookings(elig);
    if (elig.length > 0 && !issueBookingId) {
      setIssueBookingId(elig[0].booking_id);
    }
  };

  useEffect(() => {
    void load(query || undefined);
  }, [refreshKey]);

  const handleIssue = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!issueBookingId) return;
    setMessage(null);
    try {
      const issued = await api.opsIssueVoucher(issueBookingId, issueType);
      setMessage({
        type: 'success',
        text: `Issued ${issued.voucher_type} voucher ${issued.voucher_code} (₹${issued.amount}).`,
      });
      await load(query || undefined);
      onMutated();
    } catch (err) {
      setMessage({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to issue voucher',
      });
    }
  };

  const handleRedeem = async (code: string) => {
    setMessage(null);
    try {
      const updated = await api.opsRedeemVoucher(code, merchant);
      setMessage({
        type: 'success',
        text: `Voucher ${updated.voucher_code} validated & redeemed at ${updated.merchant_location}.`,
      });
      await load(query || undefined);
      onMutated();
    } catch (err) {
      setMessage({
        type: 'error',
        text: err instanceof Error ? err.message : 'Redemption failed',
      });
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
          <PlusCircle size={20} color="var(--navy-900)" />
          <h2 style={{ margin: 0, fontSize: '20px' }}>Issue Policy-Eligible Recovery Voucher</h2>
        </div>
        <form onSubmit={handleIssue} className="grid grid-3">
          <div>
            <label className="label">Eligible Airline PNR</label>
            <select
              className="select"
              value={issueBookingId}
              onChange={(e) => setIssueBookingId(e.target.value)}
            >
              {bookings.map((b) => (
                <option key={b.booking_id} value={b.booking_id}>
                  {b.pnr} — {b.passenger_name} ({b.original_or_active_flight})
                </option>
              ))}
              {bookings.length === 0 && <option value="">No currently eligible disrupted PNRs</option>}
            </select>
          </div>
          <div>
            <label className="label">Voucher Type</label>
            <select
              className="select"
              value={issueType}
              onChange={(e) => setIssueType(e.target.value as 'MEAL' | 'HOTEL' | 'LOUNGE')}
            >
              <option value="MEAL">MEAL Voucher</option>
              <option value="HOTEL">HOTEL Voucher</option>
              <option value="LOUNGE">LOUNGE Pass</option>
            </select>
          </div>
          <div style={{ display: 'flex', alignItems: 'flex-end' }}>
            <button className="btn btn-primary" type="submit" disabled={!issueBookingId}>
              Issue Voucher to Passenger Wallet
            </button>
          </div>
        </form>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '14px' }}>
          <Ticket size={20} color="var(--navy-900)" />
          <h2 style={{ margin: 0, fontSize: '20px' }}>Voucher Validation & Redemption</h2>
        </div>

        <div className="grid grid-2" style={{ marginBottom: '14px' }}>
          <div>
            <label className="label">Search Voucher Code or PNR</label>
            <div style={{ display: 'flex', gap: '8px' }}>
              <input
                className="input"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. MEAL-..."
              />
              <button className="btn btn-outline" onClick={() => void load(query || undefined)}>
                Filter
              </button>
            </div>
          </div>
          <div>
            <label className="label">Merchant / Lounge Location</label>
            <input
              className="input"
              value={merchant}
              onChange={(e) => setMerchant(e.target.value)}
            />
          </div>
        </div>

        {message && (
          <div className={`alert-banner ${message.type === 'success' ? 'alert-sky' : 'alert-red'}`}>
            {message.text}
          </div>
        )}

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Voucher Code</th>
                <th>PNR</th>
                <th>Type</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Issued</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {vouchers.map((v) => (
                <tr key={v.id}>
                  <td className="mono">
                    <strong>{v.voucher_code}</strong>
                  </td>
                  <td className="mono">{v.pnr || '—'}</td>
                  <td>{v.voucher_type}</td>
                  <td>
                    {v.currency} {v.amount.toFixed(0)}
                  </td>
                  <td>
                    <StatusBadge status={v.status} />
                  </td>
                  <td>{formatDateTime(v.issued_at)}</td>
                  <td>
                    <button
                      className="btn btn-success"
                      style={{ padding: '6px 10px', fontSize: '12px' }}
                      disabled={v.status !== 'ISSUED'}
                      onClick={() => void handleRedeem(v.voucher_code)}
                    >
                      <CheckCircle size={14} />
                      {v.status === 'REDEEMED' ? 'Redeemed' : 'Validate & Redeem'}
                    </button>
                  </td>
                </tr>
              ))}
              {vouchers.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ textAlign: 'center', color: 'var(--slate-500)', padding: '20px' }}>
                    No vouchers issued for this airline yet.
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

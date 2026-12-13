import React from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { AlertCircle, Plane } from 'lucide-react';
import { formatDateTime, formatTime } from '../../utils/format';
import type { BookingDetail } from '../../types';

export const BoardingPassPage: React.FC<{ booking: BookingDetail | null }> = ({ booking }) => {
  if (!booking || !booking.boarding_pass) {
    return <div className="card">No active boarding pass available for this booking.</div>;
  }

  const bp = booking.boarding_pass;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', maxWidth: '820px' }}>
      <div className="alert-banner alert-sky" style={{ marginBottom: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <AlertCircle size={18} />
          <span>{bp.simulation_notice}</span>
        </div>
      </div>

      <div className="boarding-pass">
        <div className="boarding-pass-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Plane size={22} />
            <div>
              <div style={{ fontWeight: 700, fontSize: '18px' }}>AIR SYNC AI BOARDING PASS</div>
              <div style={{ fontSize: '12px', opacity: 0.8 }}>
                PNR <span className="mono">{bp.pnr}</span> • Issued {formatDateTime(bp.issued_at)}
              </div>
            </div>
          </div>
          <span className="badge badge-sky" style={{ fontSize: '13px' }}>
            {bp.boarding_group}
          </span>
        </div>

        <div className="boarding-pass-body">
          <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '20px', flexWrap: 'wrap' }}>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>FROM</div>
                <div style={{ fontSize: '34px', fontWeight: 800, color: 'var(--navy-900)' }}>
                  {bp.origin_code}
                </div>
              </div>
              <Plane size={22} color="var(--sky-500)" />
              <div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>TO</div>
                <div style={{ fontSize: '34px', fontWeight: 800, color: 'var(--navy-900)' }}>
                  {bp.destination_code}
                </div>
              </div>
              <div style={{ marginLeft: 'auto' }}>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>FLIGHT</div>
                <div style={{ fontSize: '22px', fontWeight: 700 }}>{bp.flight_number}</div>
              </div>
            </div>

            <div className="grid grid-4" style={{ borderTop: '1px dashed var(--slate-200)', paddingTop: '16px' }}>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>PASSENGER</div>
                <div style={{ fontWeight: 700 }}>{bp.passenger_name}</div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>SEAT</div>
                <div style={{ fontWeight: 700, fontSize: '18px', color: 'var(--sky-600)' }}>
                  {bp.seat_number}
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>TERMINAL / GATE</div>
                <div style={{ fontWeight: 700 }}>
                  {bp.terminal} / {bp.gate}
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>BOARDING TIME</div>
                <div style={{ fontWeight: 700 }}>{formatTime(bp.boarding_time)}</div>
              </div>
            </div>

            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              Departure: <strong>{formatDateTime(bp.departure_time)}</strong> • Arrival:{' '}
              <strong>{formatDateTime(bp.arrival_time)}</strong>
            </div>
          </div>

          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              padding: '14px',
              background: 'var(--slate-50)',
              borderRadius: '14px',
              border: '1px solid var(--slate-200)',
            }}
          >
            <QRCodeSVG value={bp.qr_payload} size={146} />
            <div className="mono" style={{ fontSize: '11px', marginTop: '8px', color: 'var(--slate-700)' }}>
              {bp.pnr}-{bp.flight_number}-{bp.seat_number}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

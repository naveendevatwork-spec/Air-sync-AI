import React from 'react';

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const s = status.toUpperCase();
  let cls = 'badge-slate';
  if (['ON_TIME', 'CONFIRMED', 'REBOOKED', 'ARRIVED', 'ISSUED', 'SYNCED', 'LOW'].includes(s)) {
    cls = 'badge-green';
  } else if (['DELAYED', 'DISRUPTED', 'TRANSFER', 'IN_TRANSIT', 'MEDIUM', 'BOARDING'].includes(s)) {
    cls = 'badge-amber';
  } else if (['CANCELLED', 'EXCEPTION', 'CRITICAL', 'HIGH', 'EXPIRED'].includes(s)) {
    cls = 'badge-red';
  } else if (['LOADED', 'CHECKED_IN', 'SECURITY_SCREENING', 'REDEEMED'].includes(s)) {
    cls = 'badge-sky';
  }

  return <span className={`badge ${cls}`}>{s.replaceAll('_', ' ')}</span>;
};

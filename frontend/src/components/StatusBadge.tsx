import React from 'react';

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const s = status.toUpperCase().replaceAll(' ', '_');
  let cls = 'badge-slate';
  if (
    [
      'ON_TIME',
      'ON_SCHEDULE',
      'CONFIRMED',
      'REBOOKED',
      'ARRIVED',
      'AVAILABLE_FOR_COLLECTION',
      'CAROUSEL',
      'ISSUED',
      'SYNCED',
      'LOW',
      'LANDED',
    ].includes(s)
  ) {
    cls = 'badge-green';
  } else if (
    [
      'DELAYED',
      'DISRUPTED',
      'TRANSFER',
      'IN_TRANSIT',
      'MEDIUM',
      'BOARDING',
      'AFFECTED',
      'NOTIFIED',
      'RECOVERY_OPTIONS_AVAILABLE',
      'OFFER_ACCEPTED',
      'REBOOKING_PENDING',
      'ASSISTANCE_REQUESTED',
    ].includes(s)
  ) {
    cls = 'badge-amber';
  } else if (
    ['CANCELLED', 'EXCEPTION', 'MISROUTED', 'MISSING', 'CRITICAL', 'HIGH', 'EXPIRED', 'REFUND_REQUESTED'].includes(s)
  ) {
    cls = 'badge-red';
  } else if (
    ['LOADED', 'CHECKED_IN', 'SECURITY_SCREENING', 'REDEEMED', 'DEPARTED'].includes(s)
  ) {
    cls = 'badge-sky';
  } else if (s === 'NOT_RECEIVED') {
    cls = 'badge-slate';
  }

  return <span className={`badge ${cls}`}>{s.replaceAll('_', ' ')}</span>;
};

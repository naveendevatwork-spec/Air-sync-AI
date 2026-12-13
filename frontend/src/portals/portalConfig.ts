export type PortalMode = 'passenger' | 'staff';

export function resolvePortalMode(): PortalMode {
  const envMode = (import.meta.env.VITE_PORTAL_MODE || '').toLowerCase();
  if (envMode === 'staff') return 'staff';
  if (envMode === 'passenger') return 'passenger';
  if (typeof window !== 'undefined' && window.location.port === '5174') {
    return 'staff';
  }
  return 'passenger';
}

export function getPortalUrl(target: PortalMode): string {
  if (target === 'staff' && import.meta.env.VITE_STAFF_PORTAL_URL) {
    return import.meta.env.VITE_STAFF_PORTAL_URL;
  }
  if (target === 'passenger' && import.meta.env.VITE_PASSENGER_PORTAL_URL) {
    return import.meta.env.VITE_PASSENGER_PORTAL_URL;
  }
  if (typeof window !== 'undefined') {
    const { protocol, hostname } = window.location;
    return `${protocol}//${hostname}:${target === 'staff' ? '5174' : '5173'}`;
  }
  return target === 'staff' ? 'http://localhost:5174' : 'http://localhost:5173';
}

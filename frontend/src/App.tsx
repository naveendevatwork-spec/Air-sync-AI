import React, { Suspense, useEffect } from 'react';
import { resolvePortalMode } from './portals/portalConfig';

const PassengerPortalApp = React.lazy(() => import('./portals/PassengerPortalApp'));
const StaffPortalApp = React.lazy(() => import('./portals/StaffPortalApp'));

const PortalFallback: React.FC<{ portal: 'passenger' | 'staff' }> = ({ portal }) => (
  <div
    style={{
      minHeight: '100vh',
      display: 'grid',
      placeItems: 'center',
      background: '#0b1e3d',
      color: '#ffffff',
      fontSize: '15px',
      fontWeight: 600,
    }}
  >
    Loading {portal === 'staff' ? 'Airline Operations Staff Portal' : 'Air sync AI Passenger Portal'}...
  </div>
);

export const App: React.FC = () => {
  const portalMode = resolvePortalMode();

  useEffect(() => {
    document.title =
      portalMode === 'staff'
        ? 'Air sync AI — Airline Operations Staff Portal'
        : 'Air sync AI — Passenger Travel Portal';
  }, [portalMode]);

  return (
    <Suspense fallback={<PortalFallback portal={portalMode} />}>
      {portalMode === 'staff' ? <StaffPortalApp /> : <PassengerPortalApp />}
    </Suspense>
  );
};

export default App;

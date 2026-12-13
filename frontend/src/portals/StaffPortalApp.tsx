import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { StaffLayout } from '../layouts/StaffLayout';
import { StaffAuthPage } from '../features/auth/StaffAuthPage';
import { OpsOverviewPage } from '../features/ops/OpsOverviewPage';
import { OpsFlightsPage } from '../features/ops/OpsFlightsPage';
import { OpsPassengersPage } from '../features/ops/OpsPassengersPage';
import { OpsBaggagePage } from '../features/ops/OpsBaggagePage';
import { OpsPoliciesPage } from '../features/ops/OpsPoliciesPage';
import { usePortalSession } from './usePortalSession';

export const StaffPortalApp: React.FC = () => {
  const {
    user,
    setUser,
    refreshKey,
    triggerRefresh,
    connected,
    lastAlert,
    dismissAlert,
    handleLogout,
  } = usePortalSession('staff');

  if (!user) {
    return (
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<StaffAuthPage onAuthenticated={setUser} />} />
          <Route path="/staff/login" element={<StaffAuthPage onAuthenticated={setUser} />} />
          <Route path="/ops/login" element={<StaffAuthPage onAuthenticated={setUser} />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    );
  }

  return (
    <BrowserRouter>
      <StaffLayout
        user={user}
        wsConnected={connected}
        liveAlert={lastAlert}
        onDismissAlert={dismissAlert}
        onLogout={handleLogout}
      >
        <Routes>
          <Route path="/" element={<Navigate to="/ops" replace />} />
          <Route
            path="/ops"
            element={<OpsOverviewPage refreshKey={refreshKey} onMutated={triggerRefresh} />}
          />
          <Route
            path="/ops/flights"
            element={<OpsFlightsPage refreshKey={refreshKey} onMutated={triggerRefresh} />}
          />
          <Route
            path="/ops/passengers"
            element={<OpsPassengersPage refreshKey={refreshKey} onMutated={triggerRefresh} />}
          />
          <Route path="/ops/bookings" element={<Navigate to="/ops/passengers" replace />} />
          <Route path="/ops/disruptions" element={<Navigate to="/ops/flights" replace />} />
          <Route path="/ops/recovery" element={<Navigate to="/ops/passengers" replace />} />
          <Route
            path="/ops/baggage"
            element={<OpsBaggagePage refreshKey={refreshKey} onMutated={triggerRefresh} />}
          />
          <Route path="/ops/vouchers" element={<Navigate to="/ops/passengers" replace />} />
          <Route
            path="/ops/policies"
            element={<OpsPoliciesPage refreshKey={refreshKey} onMutated={triggerRefresh} />}
          />
          <Route path="/ops/notifications" element={<Navigate to="/ops" replace />} />
          <Route path="/ops/monitoring" element={<Navigate to="/ops" replace />} />
          <Route path="/ops/settings" element={<Navigate to="/ops" replace />} />
          <Route path="*" element={<Navigate to="/ops" replace />} />
        </Routes>
      </StaffLayout>
    </BrowserRouter>
  );
};

export default StaffPortalApp;

import React, { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { StaffLayout } from './layouts/StaffLayout';
import { PassengerAuthPage } from './features/auth/PassengerAuthPage';
import { StaffAuthPage } from './features/auth/StaffAuthPage';
import { PassengerApp } from './features/passenger/PassengerApp';
import { OpsOverviewPage } from './features/ops/OpsOverviewPage';
import { OpsFlightsPage } from './features/ops/OpsFlightsPage';
import { OpsPassengersPage } from './features/ops/OpsPassengersPage';
import { OpsDisruptionsPage } from './features/ops/OpsDisruptionsPage';
import { OpsRecoveryPage } from './features/ops/OpsRecoveryPage';
import { OpsBaggagePage } from './features/ops/OpsBaggagePage';
import { OpsVouchersPage } from './features/ops/OpsVouchersPage';
import { OpsPoliciesPage } from './features/ops/OpsPoliciesPage';
import { OpsMonitoringPage } from './features/ops/OpsMonitoringPage';
import { OpsSettingsPage } from './features/ops/OpsSettingsPage';
import { clearAuth, getStoredToken, getStoredUser, setUnauthorizedHandler } from './services/api';
import { useRealtimeUpdates } from './hooks/useWebSocket';
import type { UserSummary } from './types';

export const App: React.FC = () => {
  const [user, setUser] = useState<UserSummary | null>(() =>
    getStoredToken() ? getStoredUser() : null
  );
  const [refreshKey, setRefreshKey] = useState(0);

  const handleLogout = useCallback(() => {
    clearAuth();
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(handleLogout);
    return () => setUnauthorizedHandler(null);
  }, [handleLogout]);

  const handleWsEvent = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  const { connected, lastAlert, dismissAlert } = useRealtimeUpdates(
    user?.role,
    user?.id,
    user?.airline_id,
    handleWsEvent
  );

  if (!user) {
    return (
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<PassengerAuthPage onAuthenticated={setUser} />} />
          <Route path="/passenger/login" element={<PassengerAuthPage onAuthenticated={setUser} />} />
          <Route path="/staff/login" element={<StaffAuthPage onAuthenticated={setUser} />} />
          <Route path="/ops/login" element={<StaffAuthPage onAuthenticated={setUser} />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    );
  }

  if (user.role === 'passenger') {
    return (
      <BrowserRouter>
        <PassengerApp
          user={user}
          wsConnected={connected}
          liveAlert={lastAlert}
          refreshKey={refreshKey}
          onDismissAlert={dismissAlert}
          onUserUpdated={setUser}
          onLogout={handleLogout}
        />
      </BrowserRouter>
    );
  }

  // Preserved Staff Operations Application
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
          <Route
            path="/ops"
            element={
              <OpsOverviewPage
                refreshKey={refreshKey}
                onMutated={() => setRefreshKey((k) => k + 1)}
              />
            }
          />
          <Route
            path="/ops/flights"
            element={
              <OpsFlightsPage
                refreshKey={refreshKey}
                onMutated={() => setRefreshKey((k) => k + 1)}
              />
            }
          />
          <Route path="/ops/bookings" element={<OpsPassengersPage refreshKey={refreshKey} />} />
          <Route path="/ops/passengers" element={<OpsPassengersPage refreshKey={refreshKey} />} />
          <Route
            path="/ops/disruptions"
            element={
              <OpsDisruptionsPage
                refreshKey={refreshKey}
                onMutated={() => setRefreshKey((k) => k + 1)}
              />
            }
          />
          <Route path="/ops/recovery" element={<OpsRecoveryPage refreshKey={refreshKey} />} />
          <Route
            path="/ops/baggage"
            element={
              <OpsBaggagePage
                refreshKey={refreshKey}
                onMutated={() => setRefreshKey((k) => k + 1)}
              />
            }
          />
          <Route
            path="/ops/vouchers"
            element={
              <OpsVouchersPage
                refreshKey={refreshKey}
                onMutated={() => setRefreshKey((k) => k + 1)}
              />
            }
          />
          <Route
            path="/ops/policies"
            element={
              <OpsPoliciesPage
                refreshKey={refreshKey}
                onMutated={() => setRefreshKey((k) => k + 1)}
              />
            }
          />
          <Route path="/ops/notifications" element={<OpsMonitoringPage refreshKey={refreshKey} />} />
          <Route path="/ops/monitoring" element={<OpsMonitoringPage refreshKey={refreshKey} />} />
          <Route
            path="/ops/settings"
            element={<OpsSettingsPage onMutated={() => setRefreshKey((k) => k + 1)} />}
          />
          <Route path="*" element={<Navigate to="/ops" replace />} />
        </Routes>
      </StaffLayout>
    </BrowserRouter>
  );
};

export default App;

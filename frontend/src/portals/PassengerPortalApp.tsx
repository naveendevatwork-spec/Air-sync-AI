import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { PassengerAuthPage } from '../features/auth/PassengerAuthPage';
import { PassengerApp } from '../features/passenger/PassengerApp';
import { usePortalSession } from './usePortalSession';

export const PassengerPortalApp: React.FC = () => {
  const {
    user,
    setUser,
    refreshKey,
    connected,
    lastAlert,
    dismissAlert,
    handleLogout,
  } = usePortalSession('passenger');

  if (!user) {
    return (
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<PassengerAuthPage onAuthenticated={setUser} />} />
          <Route path="/passenger/login" element={<PassengerAuthPage onAuthenticated={setUser} />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    );
  }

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
};

export default PassengerPortalApp;

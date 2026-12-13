import { useCallback, useEffect, useState } from 'react';
import {
  clearAuth,
  getStoredToken,
  getStoredUser,
  setUnauthorizedHandler,
} from '../services/api';
import { useRealtimeUpdates } from '../hooks/useWebSocket';
import type { UserSummary } from '../types';
import type { PortalMode } from './portalConfig';

/**
 * Isolated per-portal session and WebSocket subscription state.
 * Ensures a stored session for the opposite portal role is never reused across ports.
 */
export function usePortalSession(requiredRole: PortalMode) {
  const [user, setUserState] = useState<UserSummary | null>(() => {
    if (!getStoredToken()) return null;
    const stored = getStoredUser();
    if (!stored || stored.role !== requiredRole) {
      clearAuth();
      return null;
    }
    return stored;
  });
  const [refreshKey, setRefreshKey] = useState(0);

  const handleLogout = useCallback(() => {
    clearAuth();
    setUserState(null);
  }, []);

  const setUser = useCallback(
    (nextUser: UserSummary | null) => {
      if (!nextUser || nextUser.role !== requiredRole) {
        clearAuth();
        setUserState(null);
        return;
      }
      setUserState(nextUser);
    },
    [requiredRole]
  );

  const triggerRefresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(handleLogout);
    return () => setUnauthorizedHandler(null);
  }, [handleLogout]);

  const { connected, lastAlert, dismissAlert } = useRealtimeUpdates(
    user?.role,
    user?.id,
    user?.airline_id,
    triggerRefresh
  );

  return {
    user,
    setUser,
    refreshKey,
    triggerRefresh,
    connected,
    lastAlert,
    dismissAlert,
    handleLogout,
  };
}

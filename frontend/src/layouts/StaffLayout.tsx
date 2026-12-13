import React from 'react';
import { AppShell } from './AppShell';
import type { UserSummary } from '../types';

interface StaffLayoutProps {
  user: UserSummary;
  wsConnected: boolean;
  liveAlert: string | null;
  onDismissAlert: () => void;
  onLogout: () => void;
  children: React.ReactNode;
}

export const StaffLayout: React.FC<StaffLayoutProps> = (props) => {
  return <AppShell {...props} />;
};

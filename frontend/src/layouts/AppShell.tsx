import React, { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Bell,
  Briefcase,
  Building2,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Luggage,
  Menu,
  Plane,
  PlaneTakeoff,
  QrCode,
  RefreshCw,
  Search,
  Settings,
  Ticket,
  User,
  Users,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import type { UserSummary } from '../types';

interface AppShellProps {
  user: UserSummary;
  wsConnected: boolean;
  liveAlert: string | null;
  onDismissAlert: () => void;
  onLogout: () => void;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({
  user,
  wsConnected,
  liveAlert,
  onDismissAlert,
  onLogout,
  children,
}) => {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const navigate = useNavigate();

  const passengerLinks = [
    { to: '/passenger', label: 'Home', icon: LayoutDashboard, end: true },
    { to: '/passenger/search', label: 'Search Flights', icon: Search },
    { to: '/passenger/trips', label: 'My Trips', icon: Briefcase },
    { to: '/passenger/flights', label: 'Flight Status', icon: Plane },
    { to: '/passenger/boarding-pass', label: 'Boarding Pass', icon: QrCode },
    { to: '/passenger/baggage', label: 'Baggage Tracker', icon: Luggage },
    { to: '/passenger/recovery', label: 'Disruption Recovery', icon: RefreshCw },
    { to: '/passenger/notifications', label: 'Notifications', icon: Bell },
    { to: '/passenger/history', label: 'Travel History', icon: History },
    { to: '/passenger/profile', label: 'Profile', icon: User },
  ];

  const opsLinks = [
    { to: '/ops', label: 'Overview', icon: LayoutDashboard, end: true },
    { to: '/ops/flights', label: 'Flight Management', icon: PlaneTakeoff },
    { to: '/ops/bookings', label: 'Passengers & Bookings', icon: Users },
    { to: '/ops/disruptions', label: 'Disruption Management', icon: AlertTriangle },
    { to: '/ops/recovery', label: 'Rebooking & Recovery', icon: RefreshCw },
    { to: '/ops/baggage', label: 'Baggage Operations', icon: Luggage },
    { to: '/ops/vouchers', label: 'Voucher Management', icon: Ticket },
    { to: '/ops/policies', label: 'Company Policies', icon: FileText },
    { to: '/ops/notifications', label: 'Notifications & Ops', icon: Activity },
    { to: '/ops/settings', label: 'Airline Settings', icon: Settings },
  ];

  const links = user.role === 'staff' ? opsLinks : passengerLinks;

  const toggleMenu = () => {
    if (window.innerWidth <= 768) {
      setSidebarOpen((v) => !v);
    } else {
      setSidebarCollapsed((v) => !v);
    }
  };

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''} ${sidebarCollapsed ? 'collapsed' : ''}`}>
        <div className="brand-block">
          <div className="brand-icon">
            <Plane size={22} />
          </div>
          <div>
            <div className="brand-title">Air sync AI</div>
            <div className="brand-sub">
              {user.role === 'staff' && user.airline_name
                ? `${user.airline_name} (${user.airline_code})`
                : 'Multi-Airline Platform'}
            </div>
          </div>
        </div>

        <nav className="nav-section">
          <div className="nav-label">
            {user.role === 'staff'
              ? `${user.airline_code || 'Airline'} Operations`
              : 'Passenger Portal'}
          </div>
          {links.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              >
                <Icon size={17} />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div style={{ fontSize: '13px', padding: '0 6px' }}>
            <div style={{ fontWeight: 600 }}>{user.full_name}</div>
            <div style={{ fontSize: '11px', opacity: 0.72 }}>
              {user.role === 'staff'
                ? `${user.airline_name || 'Airline'} Staff`
                : user.email}
            </div>
          </div>
          <button
            className="btn btn-outline"
            style={{ width: '100%', justifyContent: 'center', fontSize: '13px' }}
            onClick={() => {
              onLogout();
              navigate(user.role === 'staff' ? '/staff/login' : '/login');
            }}
          >
            <LogOut size={15} />
            Sign Out
          </button>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="mobile-menu-btn"
              onClick={toggleMenu}
              aria-label="Toggle Navigation Menu"
              title="Toggle Navigation Menu"
            >
              {sidebarOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
            <div>
              <div style={{ fontWeight: 700, fontSize: '15px', color: 'var(--navy-900)' }}>
                {user.role === 'staff'
                  ? `${user.airline_name || 'Airline'} Operations Control Center`
                  : 'Passenger Self-Service Travel & Recovery'}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                {user.role === 'staff' && user.airline_name
                  ? `Signed in as ${user.airline_name} (${user.airline_code}) Company Staff`
                  : 'Intelligent Multi-Airline Disruption Recovery Platform'}
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span className={`badge ${wsConnected ? 'badge-green' : 'badge-amber'}`}>
              {wsConnected ? <Wifi size={13} /> : <WifiOff size={13} />}
              {wsConnected ? 'Live Sync Active' : 'Reconnecting'}
            </span>
            {user.role === 'staff' && user.airline_name && (
              <span className="badge badge-amber">
                <Building2 size={13} />
                {user.airline_name} ({user.airline_code})
              </span>
            )}
            <span className="badge badge-sky">
              <Briefcase size={13} />
              {user.role.toUpperCase()}
            </span>
          </div>
        </header>

        <main className="page-content">
          {liveAlert && (
            <div className="alert-banner alert-amber">
              <div>
                <strong>Real-Time Alert:</strong> {liveAlert}
              </div>
              <button
                className="btn btn-outline"
                style={{ padding: '6px 10px' }}
                onClick={onDismissAlert}
              >
                Dismiss
              </button>
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
};

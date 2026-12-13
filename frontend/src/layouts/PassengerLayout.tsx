import React from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  Briefcase,
  Home,
  LogOut,
  Plane,
  Search,
  Sparkles,
  User,
  Wifi,
  WifiOff,
} from 'lucide-react';
import type { UserSummary } from '../types';
import '../styles/passenger.css';

interface PassengerLayoutProps {
  user: UserSummary;
  wsConnected: boolean;
  unreadCount: number;
  liveAlert: string | null;
  onDismissAlert: () => void;
  onLogout: () => void;
  children: React.ReactNode;
}

export const PassengerLayout: React.FC<PassengerLayoutProps> = ({
  user,
  wsConnected,
  unreadCount,
  liveAlert,
  onDismissAlert,
  onLogout,
  children,
}) => {
  const navigate = useNavigate();
  const location = useLocation();
  const isAssistRoute = location.pathname.startsWith('/passenger/assist');

  const navItems = [
    { to: '/passenger', label: 'Home', shortLabel: 'Home', icon: Home, end: true },
    { to: '/passenger/book', label: 'Book Flight', shortLabel: 'Book', icon: Search },
    { to: '/passenger/trips', label: 'My Trips', shortLabel: 'Trips', icon: Briefcase },
    {
      to: '/passenger/assist',
      label: 'Travel Assist',
      shortLabel: 'Assist',
      icon: Sparkles,
      isAssist: true,
    },
    {
      to: '/passenger/notifications',
      label: 'Notifications',
      shortLabel: 'Alerts',
      icon: Bell,
      badge: unreadCount > 0 ? unreadCount : undefined,
    },
    { to: '/passenger/profile', label: 'Profile', shortLabel: 'Profile', icon: User },
  ];

  return (
    <div className="pax-shell">
      <aside className="pax-sidebar">
        <div className="pax-brand">
          <div className="pax-brand-mark">
            <Plane size={19} />
          </div>
          <div>
            <div style={{ fontWeight: 800, fontSize: '16px', color: 'var(--pax-navy-900)' }}>
              Air sync AI
            </div>
            <div style={{ fontSize: '11px', color: 'var(--pax-muted)' }}>Passenger Travel App</div>
          </div>
        </div>

        <nav className="pax-nav">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `pax-nav-link ${item.isAssist ? 'assist' : ''} ${isActive ? 'active' : ''}`
                }
              >
                <Icon size={18} />
                <span style={{ flex: 1 }}>{item.label}</span>
                {item.badge !== undefined && (
                  <span
                    style={{
                      background: 'var(--pax-royal-600)',
                      color: '#fff',
                      fontSize: '11px',
                      fontWeight: 700,
                      padding: '2px 7px',
                      borderRadius: '999px',
                    }}
                  >
                    {item.badge}
                  </span>
                )}
              </NavLink>
            );
          })}
        </nav>

        <div style={{ borderTop: '1px solid var(--pax-border)', paddingTop: '14px', display: 'grid', gap: '10px' }}>
          <div style={{ padding: '0 6px' }}>
            <div style={{ fontWeight: 700, fontSize: '13px', color: 'var(--pax-navy-900)' }}>
              {user.full_name}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--pax-muted)', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {user.email}
            </div>
          </div>
          <button
            className="btn btn-outline"
            style={{ width: '100%', minHeight: '40px', fontSize: '13px' }}
            onClick={() => {
              onLogout();
              navigate('/login');
            }}
          >
            <LogOut size={15} />
            Sign Out
          </button>
        </div>
      </aside>

      <div className="pax-main">
        {!isAssistRoute && (
          <header className="pax-topbar">
            <div className="pax-mobile-brand">
              <div className="pax-brand-mark" style={{ width: '32px', height: '32px', borderRadius: '9px' }}>
                <Plane size={16} />
              </div>
              <span style={{ fontWeight: 800, fontSize: '15px', color: 'var(--pax-navy-900)' }}>
                Air sync AI
              </span>
            </div>

            <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--pax-muted)' }}>
              Air sync AI Passenger
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span className={`badge ${wsConnected ? 'badge-green' : 'badge-amber'}`}>
                {wsConnected ? <Wifi size={12} /> : <WifiOff size={12} />}
                {wsConnected ? 'Live' : 'Syncing'}
              </span>
              <NavLink
                to="/passenger/notifications"
                className="btn btn-outline"
                style={{ padding: '6px 10px', minHeight: '34px', position: 'relative' }}
                aria-label="Notifications"
              >
                <Bell size={15} />
                {unreadCount > 0 && (
                  <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--pax-royal-600)' }}>
                    {unreadCount}
                  </span>
                )}
              </NavLink>
            </div>
          </header>
        )}

        <main className={`pax-content ${isAssistRoute ? 'pax-content-chat' : ''}`}>
          {liveAlert && (
            <div className="alert-banner alert-amber" style={{ marginBottom: '16px' }}>
              <div>
                <strong>Live Flight Update:</strong> {liveAlert}
              </div>
              <button
                className="btn btn-outline"
                style={{ padding: '6px 12px' }}
                onClick={onDismissAlert}
              >
                Dismiss
              </button>
            </div>
          )}
          {children}
        </main>
      </div>

      {/* Native Android / Mobile Bottom Navigation */}
      <nav className="pax-bottom-nav" aria-label="Mobile Navigation">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `pax-bottom-link ${isActive ? 'active' : ''}`}
            >
              <div style={{ position: 'relative', display: 'inline-flex' }}>
                <Icon size={18} />
                {item.badge !== undefined && (
                  <span
                    style={{
                      position: 'absolute',
                      top: '-4px',
                      right: '-7px',
                      width: '8px',
                      height: '8px',
                      borderRadius: '50%',
                      background: '#dc2626',
                    }}
                  />
                )}
              </div>
              <span>{item.shortLabel}</span>
            </NavLink>
          );
        })}
      </nav>
    </div>
  );
};

import React, { useEffect, useState } from 'react';
import { Bell, CheckCheck } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { NotificationItem } from '../../types';

export const PassengerNotificationsPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      setItems(await api.getNotifications());
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  const markOne = async (id: string) => {
    await api.markNotificationRead(id);
    await load();
  };

  const markAll = async () => {
    await api.markAllNotificationsRead();
    await load();
  };

  const unread = items.filter((n) => !n.is_read).length;

  return (
    <div className="card">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '10px',
          marginBottom: '16px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Bell size={20} color="var(--navy-900)" />
          <div>
            <h2 style={{ margin: 0, fontSize: '20px' }}>Notifications & Alerts ({unread} Unread)</h2>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              Real-time flight delays, gate updates, rebooking confirmations, and voucher alerts
            </div>
          </div>
        </div>
        {unread > 0 && (
          <button className="btn btn-outline" onClick={() => void markAll()}>
            <CheckCheck size={15} /> Mark All Read
          </button>
        )}
      </div>

      {loading ? (
        <p>Loading notifications...</p>
      ) : items.length === 0 ? (
        <div style={{ fontSize: '14px', color: 'var(--slate-500)' }}>
          No notifications yet. Book a flight or trigger a flight update to see live notifications.
        </div>
      ) : (
        <div style={{ display: 'grid', gap: '10px' }}>
          {items.map((n) => (
            <div
              key={n.id}
              style={{
                padding: '12px 14px',
                borderRadius: '12px',
                border: n.is_read ? '1px solid var(--slate-200)' : '2px solid var(--sky-500)',
                background: n.is_read ? '#fff' : '#f0f9ff',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: '12px',
                flexWrap: 'wrap',
              }}
            >
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <strong>{n.title}</strong>
                  <StatusBadge status={n.notification_type} />
                  {!n.is_read && <span className="badge badge-sky">NEW</span>}
                </div>
                <div style={{ fontSize: '13px', color: 'var(--slate-700)', marginTop: '4px' }}>
                  {n.message}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--slate-500)', marginTop: '4px' }}>
                  {formatDateTime(n.created_at)}
                </div>
              </div>
              {!n.is_read && (
                <button
                  className="btn btn-outline"
                  style={{ padding: '5px 10px', fontSize: '12px' }}
                  onClick={() => void markOne(n.id)}
                >
                  Mark Read
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

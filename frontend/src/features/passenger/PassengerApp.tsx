import React, { useCallback, useEffect, useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { PassengerLayout } from '../../layouts/PassengerLayout';
import { PassengerHomePage } from './PassengerHomePage';
import { BookFlightPage } from './BookFlightPage';
import { MyTripsPage } from './MyTripsPage';
import { TripDetailPage } from './TripDetailPage';
import { AssistantPage } from './AssistantPage';
import { PassengerNotificationsPage } from './PassengerNotificationsPage';
import { ProfilePage } from './ProfilePage';
import { api } from '../../services/api';
import type { BookingDetail, NotificationItem, UserSummary } from '../../types';

interface PassengerAppProps {
  user: UserSummary;
  wsConnected: boolean;
  liveAlert: string | null;
  refreshKey: number;
  onDismissAlert: () => void;
  onUserUpdated: (user: UserSummary) => void;
  onLogout: () => void;
}

export const PassengerApp: React.FC<PassengerAppProps> = ({
  user,
  wsConnected,
  liveAlert,
  refreshKey,
  onDismissAlert,
  onUserUpdated,
  onLogout,
}) => {
  const [bookings, setBookings] = useState<BookingDetail[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [selectedBookingId, setSelectedBookingId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadPassengerState = useCallback(async (preferredId?: string) => {
    setLoading(true);
    try {
      const [bList, nList] = await Promise.all([
        api.getBookings(),
        api.getNotifications().catch(() => []),
      ]);
      setBookings(bList);
      setNotifications(nList);
      const target =
        bList.find((b) => b.id === (preferredId || selectedBookingId)) ?? bList[0] ?? null;
      if (target) setSelectedBookingId(target.id);
    } catch {
      // handled cleanly by 401 unauthorized listener if session invalid
    } finally {
      setLoading(false);
    }
  }, [selectedBookingId]);

  useEffect(() => {
    void loadPassengerState();
  }, [user.id, refreshKey]);

  const activeBooking =
    bookings.find((b) => b.id === selectedBookingId) ?? bookings[0] ?? null;
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <PassengerLayout
      user={user}
      wsConnected={wsConnected}
      unreadCount={unreadCount}
      liveAlert={liveAlert}
      onDismissAlert={onDismissAlert}
      onLogout={onLogout}
    >
      <Routes>
        <Route
          path="/passenger"
          element={
            <PassengerHomePage
              user={user}
              bookings={bookings}
              notifications={notifications}
              loading={loading}
            />
          }
        />
        <Route
          path="/passenger/book"
          element={
            <BookFlightPage
              user={user}
              onBookingConfirmed={(id) => loadPassengerState(id)}
            />
          }
        />
        <Route
          path="/passenger/trips"
          element={
            <MyTripsPage
              bookings={bookings}
              loading={loading}
              onUpdated={() => loadPassengerState()}
            />
          }
        />
        <Route
          path="/passenger/trips/:bookingId"
          element={
            <TripDetailPage
              bookings={bookings}
              refreshKey={refreshKey}
              onSelectBooking={setSelectedBookingId}
              onUpdated={() => loadPassengerState()}
            />
          }
        />
        <Route
          path="/passenger/assist"
          element={
            <AssistantPage
              booking={activeBooking}
              bookings={bookings}
              onSelectBooking={setSelectedBookingId}
              onActionExecuted={() => loadPassengerState()}
            />
          }
        />
        <Route
          path="/passenger/notifications"
          element={<PassengerNotificationsPage refreshKey={refreshKey} />}
        />
        <Route
          path="/passenger/profile"
          element={
            <ProfilePage
              user={user}
              onUserUpdated={onUserUpdated}
              onLogout={onLogout}
            />
          }
        />
        {/* Clean aliases preserving old deep-links */}
        <Route path="/passenger/search" element={<Navigate to="/passenger/book" replace />} />
        <Route path="/passenger/flights" element={<Navigate to="/passenger/book" replace />} />
        <Route path="/passenger/assistant" element={<Navigate to="/passenger/assist" replace />} />
        <Route path="/passenger/recovery" element={<Navigate to="/passenger/trips" replace />} />
        <Route path="/passenger/rebook" element={<Navigate to="/passenger/trips" replace />} />
        <Route path="/passenger/vouchers" element={<Navigate to="/passenger/trips" replace />} />
        <Route path="/passenger/boarding-pass" element={<Navigate to="/passenger/trips" replace />} />
        <Route path="/passenger/baggage" element={<Navigate to="/passenger/trips" replace />} />
        <Route path="/passenger/history" element={<Navigate to="/passenger/trips" replace />} />
        <Route path="*" element={<Navigate to="/passenger" replace />} />
      </Routes>
    </PassengerLayout>
  );
};

import React from 'react';
import type { BookingDetail } from '../../types';
import { TravelAssistChat } from './components/TravelAssistChat';

interface Props {
  booking: BookingDetail | null;
  bookings?: BookingDetail[];
  onSelectBooking?: (bookingId: string) => void;
  onActionExecuted: () => Promise<void>;
}

export const AssistantPage: React.FC<Props> = (props) => {
  return <TravelAssistChat {...props} />;
};

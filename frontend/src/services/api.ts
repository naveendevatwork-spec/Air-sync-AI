import type {
  AgentChatResponse,
  AgentStreamEvent,
  AgentStreamEventType,
  Airline,
  AirlinePolicyDocument,
  Airport,
  AlternativeFlight,
  BaggageRecord,
  BoardingPass,
  BookingDetail,
  DisruptionEventItem,
  Flight,
  NotificationItem,
  OpsOverview,
  PolicyChunkPreview,
  RecoveryOffer,
  SearchFlightsResponse,
  SeatItem,
  StaffAffectedPassenger,
  TokenResponse,
  UserSummary,
  Voucher,
} from '../types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

const TOKEN_KEY = 'airsync_token';
const USER_KEY = 'airsync_user';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function getStoredUser(): UserSummary | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as UserSummary;
  } catch {
    return null;
  }
}

export function saveAuth(token: string, user: UserSummary): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuth(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(fn: (() => void) | null): void {
  unauthorizedHandler = fn;
}

function formatApiError(detail: unknown, status: number): string {
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim();
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { loc?: unknown[]; msg?: string };
    const rawField = Array.isArray(first?.loc) ? String(first.loc[first.loc.length - 1] ?? '') : '';
    const field = rawField.replace(/_/g, ' ');
    const rawMsg = (first?.msg || 'Invalid input').replace(/^value error,\s*/i, '');

    if (rawField === 'email' || rawMsg.toLowerCase().includes('email')) {
      return 'Please enter a valid email address (for example, name@company.com).';
    }
    if (rawField === 'password' && rawMsg.toLowerCase().includes('at least')) {
      return 'Password must be at least 8 characters long.';
    }
    if (rawField === 'full_name') {
      return 'Please enter your full name (at least 2 characters).';
    }
    const clean = rawMsg.charAt(0).toUpperCase() + rawMsg.slice(1);
    return field ? `${field.charAt(0).toUpperCase() + field.slice(1)}: ${clean}.` : `${clean}.`;
  }
  if (status === 401) return 'Incorrect email or password. Please try again.';
  if (status === 403) return 'Access denied: you do not have permission for this airline resource.';
  if (status === 429) return 'Too many requests. Please wait a moment and try again.';
  if (status === 503) return 'This service is temporarily unavailable. Please try again shortly.';
  if (status >= 500) return 'An unexpected server error occurred. Please try again shortly.';
  return `Unable to complete your request (HTTP ${status}).`;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers: Record<string, string> = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new Error(
      'Unable to reach Air sync AI services. Please ensure the backend server is running and try again.'
    );
  }

  if (!resp.ok) {
    if (
      resp.status === 401 &&
      !path.startsWith('/auth/login') &&
      !path.startsWith('/auth/register')
    ) {
      clearAuth();
      if (unauthorizedHandler) {
        unauthorizedHandler();
      }
      throw new Error('Your session is no longer valid. Please sign in again.');
    }
    let detail: unknown = null;
    try {
      const data = await resp.json();
      detail = data?.detail;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(formatApiError(detail, resp.status));
  }
  return resp.json() as Promise<T>;
}

async function streamSsePost(
  path: string,
  payload: unknown,
  onEvent: (event: AgentStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'text/event-stream',
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new Error(
      'Unable to reach Air sync AI streaming services. Please ensure the backend is running.'
    );
  }

  if (!resp.ok) {
    if (resp.status === 401) {
      clearAuth();
      if (unauthorizedHandler) {
        unauthorizedHandler();
      }
      throw new Error('Your session has expired. Please sign in again.');
    }
    let detail: unknown = null;
    try {
      const errBody = await resp.json();
      detail = errBody?.detail;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(formatApiError(detail, resp.status));
  }

  const reader = resp.body?.getReader();
  if (!reader) {
    throw new Error('Streaming response is not supported by this browser.');
  }

  const decoder = new TextDecoder();
  let buffer = '';

  const processBlock = (block: string) => {
    const trimmed = block.trim();
    if (!trimmed) return;
    let eventName: AgentStreamEventType = 'progress_update';
    const dataLines: string[] = [];
    for (const rawLine of trimmed.split('\n')) {
      const line = rawLine.trimEnd();
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim() as AgentStreamEventType;
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) return;
    try {
      const parsed = JSON.parse(dataLines.join('\n')) as Record<string, any>;
      onEvent({ event: eventName, data: parsed });
    } catch {
      // ignore malformed keepalive comment/chunk
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      if (buffer.trim()) {
        processBlock(buffer);
      }
      break;
    }
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
    let sepIdx = buffer.indexOf('\n\n');
    while (sepIdx !== -1) {
      const block = buffer.slice(0, sepIdx);
      buffer = buffer.slice(sepIdx + 2);
      processBlock(block);
      sepIdx = buffer.indexOf('\n\n');
    }
  }
}

export const api = {
  getAirlines: () => request<Airline[]>('/airlines'),

  getAirports: () => request<Airport[]>('/airports'),

  login: (email: string, password: string) =>
    request<TokenResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    role: 'passenger' | 'staff';
    airline_id?: string;
    airline_code?: string;
    phone?: string;
  }) =>
    request<TokenResponse>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  me: () => request<UserSummary>('/auth/me'),

  updateProfile: (payload: {
    full_name?: string;
    phone?: string;
    preferred_seat_type?: 'Window' | 'Aisle' | 'Middle';
    meal_preference?: string;
  }) =>
    request<UserSummary>('/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  getFlights: (origin?: string, destination?: string, airlineCode?: string) => {
    const params = new URLSearchParams();
    if (origin) params.set('origin', origin);
    if (destination) params.set('destination', destination);
    if (airlineCode) params.set('airline_code', airlineCode);
    const qs = params.toString();
    return request<Flight[]>(`/flights${qs ? `?${qs}` : ''}`);
  },

  searchFlights: (params: {
    origin?: string;
    destination?: string;
    date?: string;
    airline_code?: string;
    passengers?: number;
    include_oag?: boolean;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.origin) qs.set('origin', params.origin);
    if (params.destination) qs.set('destination', params.destination);
    if (params.date) qs.set('date', params.date);
    if (params.airline_code) qs.set('airline_code', params.airline_code);
    if (params.passengers) qs.set('passengers', String(params.passengers));
    if (params.include_oag !== undefined) qs.set('include_oag', String(params.include_oag));
    if (params.page) qs.set('page', String(params.page));
    if (params.page_size) qs.set('page_size', String(params.page_size));
    return request<SearchFlightsResponse>(`/flights/search?${qs.toString()}`);
  },

  getFlightSeats: (flightRef: string) =>
    request<SeatItem[]>(`/flights/${encodeURIComponent(flightRef)}/seats`),

  getBookings: () => request<BookingDetail[]>('/bookings'),

  createBooking: (payload: {
    flight_ref: string;
    connecting_flight_ref?: string;
    seat_number?: string;
    check_in_baggage?: boolean;
  }) =>
    request<BookingDetail>('/bookings', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  checkinBooking: (bookingRef: string) =>
    request<BookingDetail>(`/bookings/${encodeURIComponent(bookingRef)}/checkin`, {
      method: 'POST',
    }),

  getAlternatives: (bookingId: string) =>
    request<AlternativeFlight[]>(`/bookings/${bookingId}/alternatives`),

  rebookBooking: (payload: {
    booking_id: string;
    target_flight_id: string;
    seat_number?: string;
    reason?: string;
  }) =>
    request<{
      booking: BookingDetail;
      legacy_sync: {
        status: string;
        confirmation_code: string;
        transport_mode: string;
        latency_ms: number;
      };
    }>('/bookings/rebook', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getRecoveryOffers: () => request<RecoveryOffer[]>('/recovery/offers'),

  respondRecoveryOffer: (
    offerId: string,
    payload: { decision: 'ACCEPT' | 'DECLINE'; seat_number?: string }
  ) =>
    request<{ decision: string; booking: BookingDetail }>(
      `/recovery/offers/${encodeURIComponent(offerId)}/respond`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  getNotifications: () => request<NotificationItem[]>('/notifications'),

  markNotificationRead: (notifId: string) =>
    request<NotificationItem>(`/notifications/${encodeURIComponent(notifId)}/read`, {
      method: 'POST',
    }),

  markAllNotificationsRead: () =>
    request<{ updated: number }>('/notifications/read-all', { method: 'POST' }),

  getBoardingPass: (bookingId: string) =>
    request<BoardingPass>(`/bookings/${bookingId}/boarding-pass`),

  issueVoucher: (bookingId: string, voucherType: 'MEAL' | 'HOTEL' | 'LOUNGE') =>
    request<Voucher>('/vouchers/issue', {
      method: 'POST',
      body: JSON.stringify({ booking_id: bookingId, voucher_type: voucherType }),
    }),

  getMyVouchers: () => request<Voucher[]>('/vouchers/my'),

  getBaggage: (tag: string) => request<BaggageRecord>(`/baggage/${encodeURIComponent(tag)}`),

  agentChat: (payload: { message: string; booking_id?: string; thread_id?: string }) =>
    request<AgentChatResponse>('/agent/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  agentChatStream: (
    payload: { message: string; booking_id?: string; thread_id?: string },
    onEvent: (event: AgentStreamEvent) => void,
    signal?: AbortSignal,
  ) => streamSsePost('/agent/chat/stream', payload, onEvent, signal),

  agentConfirm: (payload: { thread_id: string; approved: boolean; booking_id?: string }) =>
    request<AgentChatResponse>('/agent/confirm', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  agentConfirmStream: (
    payload: { thread_id: string; approved: boolean; booking_id?: string },
    onEvent: (event: AgentStreamEvent) => void,
    signal?: AbortSignal,
  ) => streamSsePost('/agent/confirm/stream', payload, onEvent, signal),

  // Operations Staff (strict airline-scoped on backend)
  opsOverview: () => request<OpsOverview>('/ops/overview'),

  opsFlights: (params?: {
    origin?: string;
    destination?: string;
    date?: string;
    status?: string;
    q?: string;
    include_oag?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.origin) qs.set('origin', params.origin);
    if (params?.destination) qs.set('destination', params.destination);
    if (params?.date) qs.set('date', params.date);
    if (params?.status) qs.set('status', params.status);
    if (params?.q) qs.set('q', params.q);
    if (params?.include_oag) qs.set('include_oag', 'true');
    const s = qs.toString();
    return request<Flight[]>(`/ops/flights${s ? `?${s}` : ''}`);
  },

  opsFlightDetails: (flightRef: string) =>
    request<{
      flight: Flight;
      bookings: Array<Record<string, any>>;
      baggage: BaggageRecord[];
    }>(`/ops/flights/${encodeURIComponent(flightRef)}/details`),

  opsExternalFlights: (params?: { origin?: string; destination?: string; departureDate?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.origin) qs.set('origin', params.origin);
    if (params?.destination) qs.set('destination', params.destination);
    if (params?.departureDate) qs.set('departure_date', params.departureDate);
    if (params?.limit) qs.set('limit', String(params.limit));
    const s = qs.toString();
    return request<{
      enabled: boolean;
      source: string;
      carrier_code?: string;
      flights: Array<
        Flight & {
          already_synced?: boolean;
          db_flight_id?: string | null;
          db_status?: string | null;
        }
      >;
    }>(`/ops/flights/external${s ? `?${s}` : ''}`);
  },

  opsSyncOagFlights: (limit = 10) =>
    request<{ synced_count: number; flights: Flight[] }>(
      `/ops/flights/sync-oag?limit=${limit}`,
      { method: 'POST' }
    ),

  opsUpdateFlight: (
    flightRef: string,
    payload: {
      scheduled_departure?: string;
      scheduled_arrival?: string;
      estimated_departure?: string;
      estimated_arrival?: string;
      terminal?: string;
      gate?: string;
      aircraft_type?: string;
      status?: string;
      boarding_status?: string;
      delay_minutes?: number;
      disruption_reason?: string;
      base_fare?: number;
    }
  ) =>
    request<Flight>(`/ops/flights/${encodeURIComponent(flightRef)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  opsDisruptFlight: (
    flightRef: string,
    payload: {
      status: string;
      delay_minutes: number;
      disruption_reason?: string;
      estimated_departure?: string;
      estimated_arrival?: string;
      gate?: string;
      terminal?: string;
      available_seats_override?: number | null;
      trigger_recovery?: boolean;
    }
  ) =>
    request<Flight>(`/ops/flights/${encodeURIComponent(flightRef)}/disrupt`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  opsCreateFlight: (payload: {
    flight_number: string;
    airline_code?: string;
    origin_code: string;
    destination_code: string;
    scheduled_departure: string;
    scheduled_arrival: string;
    terminal: string;
    gate: string;
    aircraft_type: string;
    stops: number;
    base_fare: number;
    seat_count: number;
  }) =>
    request<Flight>('/ops/flights', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  opsBookings: (params?: { q?: string; flight_number?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set('q', params.q);
    if (params?.flight_number) qs.set('flight_number', params.flight_number);
    if (params?.status) qs.set('status', params.status);
    const s = qs.toString();
    return request<StaffAffectedPassenger[]>(`/ops/bookings${s ? `?${s}` : ''}`);
  },

  opsPassengers: () => request<StaffAffectedPassenger[]>('/ops/passengers'),

  opsUpdateBooking: (
    bookingRef: string,
    payload: {
      checkin_status?: 'NOT_CHECKED_IN' | 'CHECKED_IN';
      boarding_status?: 'NOT_BOARDED' | 'BOARDED';
      seat_number?: string;
      booking_status?: 'CONFIRMED' | 'DISRUPTED' | 'REBOOKED' | 'CANCELLED';
    }
  ) =>
    request<{ status: string; pnr: string; seat_number: string }>(
      `/ops/bookings/${encodeURIComponent(bookingRef)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }
    ),

  opsDisruptions: () => request<DisruptionEventItem[]>('/ops/disruptions'),

  opsRecovery: () => request<RecoveryOffer[]>('/ops/recovery'),

  opsBaggageList: (q?: string, flightNumber?: string) => {
    const qs = new URLSearchParams();
    if (q) qs.set('q', q);
    if (flightNumber) qs.set('flight_number', flightNumber);
    const s = qs.toString();
    return request<BaggageRecord[]>(`/ops/baggage${s ? `?${s}` : ''}`);
  },

  opsBaggageScan: (payload: {
    baggage_tag: string;
    stage: string;
    location: string;
    airport_code?: string;
    terminal?: string;
    timestamp?: string;
    flight_number?: string;
    transfer_flight_number?: string;
    notes?: string;
  }) =>
    request<{ event: unknown; record: BaggageRecord }>('/ops/baggage/scan', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  opsVouchers: (q?: string) =>
    request<Voucher[]>(`/ops/vouchers${q ? `?q=${encodeURIComponent(q)}` : ''}`),

  opsIssueVoucher: (bookingId: string, voucherType: 'MEAL' | 'HOTEL' | 'LOUNGE', reason?: string) =>
    request<Voucher>('/ops/vouchers/issue', {
      method: 'POST',
      body: JSON.stringify({ booking_id: bookingId, voucher_type: voucherType, reason }),
    }),

  opsRedeemVoucher: (voucherCode: string, merchantLocation: string) =>
    request<Voucher>('/ops/vouchers/redeem', {
      method: 'POST',
      body: JSON.stringify({
        voucher_code: voucherCode,
        merchant_location: merchantLocation,
      }),
    }),

  opsNotifications: () => request<NotificationItem[]>('/ops/notifications'),

  opsGetSettings: () => request<Airline>('/ops/settings'),

  opsUpdateSettings: (payload: {
    support_phone?: string;
    support_email?: string;
    default_terminal?: string;
    meal_delay_threshold_min?: number;
    hotel_delay_threshold_min?: number;
    allow_interline_rebooking?: boolean;
  }) =>
    request<Airline>('/ops/settings', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  opsPolicies: (includeRegulatory = true) =>
    request<{
      airline_id: string;
      airline_code: string;
      airline_name: string;
      embedding_provider: Record<string, any>;
      documents: AirlinePolicyDocument[];
    }>(`/ops/policies?include_regulatory=${String(includeRegulatory)}`),

  opsUploadPolicy: (formData: FormData) =>
    request<AirlinePolicyDocument>('/ops/policies/upload', {
      method: 'POST',
      body: formData,
    }),

  opsPolicyDetail: (docId: string) =>
    request<{
      document: AirlinePolicyDocument;
      chunks: PolicyChunkPreview[];
    }>(`/ops/policies/${encodeURIComponent(docId)}`),

  opsActivatePolicy: (docId: string) =>
    request<AirlinePolicyDocument>(`/ops/policies/${encodeURIComponent(docId)}/activate`, {
      method: 'POST',
    }),

  opsArchivePolicy: (docId: string) =>
    request<AirlinePolicyDocument>(`/ops/policies/${encodeURIComponent(docId)}/archive`, {
      method: 'POST',
    }),

  opsDownloadPolicyBlob: async (docId: string): Promise<Blob> => {
    const token = getStoredToken();
    const resp = await fetch(`${API_BASE}/ops/policies/${encodeURIComponent(docId)}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) {
      throw new Error('Unable to download policy PDF.');
    }
    return resp.blob();
  },

  opsLegacyDemo: (pnr = 'AIR204') =>
    request<{
      airline_code: string;
      lookup: Record<string, unknown>;
      health: Record<string, unknown>;
      sample_soap_request_xml: string;
    }>(`/ops/legacy-demo?pnr=${pnr}`),

  monitoringSummary: () =>
    request<{
      metrics: Record<string, any>;
      health: Record<string, any>;
    }>('/monitoring/metrics-summary'),

  monitoringEvents: () =>
    request<{
      mode: string;
      events: Array<{
        event_id: string;
        topic: string;
        event_type: string;
        timestamp: string;
        payload: Record<string, unknown>;
      }>;
    }>('/monitoring/events'),
};

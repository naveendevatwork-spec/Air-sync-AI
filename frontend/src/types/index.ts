export type UserRole = 'passenger' | 'staff';

export interface Airport {
  code: string;
  name: string;
  city: string;
  country: string;
  timezone_name: string;
  terminals: string;
  lounges: string;
  transfer_desk_location: string;
}

export interface Airline {
  id: string;
  code: string;
  name: string;
  alliance: string;
  support_phone: string;
  support_email: string;
  default_terminal: string;
  meal_delay_threshold_min: number;
  hotel_delay_threshold_min: number;
  allow_interline_rebooking: boolean;
  is_active: boolean;
}

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  airline_id?: string | null;
  airline_code?: string | null;
  airline_name?: string | null;
  loyalty_tier?: string | null;
  frequent_flyer_number?: string | null;
  phone?: string | null;
  preferred_seat_type?: string | null;
  meal_preference?: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserSummary;
}

export interface SeatItem {
  id: string;
  seat_number: string;
  cabin_class: string;
  seat_position: string;
  is_available: boolean;
}

export interface Flight {
  id: string;
  flight_number: string;
  airline_id?: string | null;
  airline_code: string;
  airline_name?: string;
  origin_code: string;
  origin_city?: string;
  destination_code: string;
  destination_city?: string;
  scheduled_departure: string;
  scheduled_arrival: string;
  estimated_departure: string;
  estimated_arrival: string;
  status: 'ON_TIME' | 'DELAYED' | 'CANCELLED' | 'BOARDING' | 'DEPARTED' | 'LANDED';
  boarding_status?: 'NOT_STARTED' | 'BOARDING' | 'FINAL_CALL' | 'GATE_CLOSED' | 'DEPARTED' | 'LANDED';
  delay_minutes: number;
  disruption_reason?: string | null;
  terminal?: string | null;
  gate?: string | null;
  aircraft_type?: string | null;
  stops: number;
  base_fare: number;
  total_seats: number;
  available_seats: number;
  duration_minutes?: number | null;
  booked_passengers?: number;
  data_source?: string;
  source_type?: 'OAG_LIVE' | 'STAFF_CREATED' | string;
  source_label?: string;
  fare_source?: 'LIVE_FARE' | 'SIMULATED_FARE' | string;
  fare_source_label?: string;
  is_live_external?: boolean;
}

export interface AlternativeFlight extends Flight {
  duration_minutes: number;
  fare_difference: number;
  suitability_score: number;
  recommendation_reason: string;
  available_seat_numbers: string[];
  strategy?: string | null;
  included_vouchers?: string[];
  data_source?: string;
  is_live_external?: boolean;
}

export interface SearchFlightsResponse {
  flights: Flight[];
  total_count: number;
  oag_count: number;
  staff_count: number;
  page?: number;
  page_size?: number;
  oag_status?: 'ok' | 'unavailable' | 'disabled' | 'skipped' | string;
  oag_error?: string | null;
  bookable_flights: Flight[];
  oag_external_schedules: Flight[];
  inventory_notice: string;
}

export interface RecoveryOffer {
  id: string;
  airline_id: string;
  booking_id: string;
  pnr?: string | null;
  target_flight_ref: string;
  target_flight_number: string;
  target_airline_code: string;
  target_airline_name: string;
  strategy: 'FASTEST' | 'BALANCED' | 'FLEXIBLE' | string;
  departure_time: string;
  arrival_time: string;
  delay_relative_minutes: number;
  duration_minutes: number;
  connection_details: string;
  seats_available: number;
  recovery_cost: number;
  included_vouchers: string[];
  suitability_score: number;
  recommendation_reason: string;
  data_source: string;
  status: 'PENDING' | 'ACCEPTED' | 'DECLINED' | 'EXPIRED' | string;
  created_at: string;
  responded_at?: string | null;
  passenger_name?: string | null;
  booking_recovery_status?: string | null;
}

export interface BoardingPass {
  id: string;
  booking_id: string;
  pnr: string;
  passenger_name: string;
  airline_code?: string | null;
  airline_name?: string | null;
  flight_number: string;
  origin_code: string;
  destination_code: string;
  departure_time: string;
  arrival_time: string;
  terminal: string;
  gate: string;
  seat_number: string;
  boarding_group: string;
  boarding_time: string;
  qr_payload: string;
  is_active: boolean;
  issued_at: string;
  simulation_notice: string;
}

export interface RebookingHistoryItem {
  id: string;
  booking_id: string;
  from_flight_number: string;
  to_flight_number: string;
  from_seat: string;
  to_seat: string;
  fare_difference: number;
  reason: string;
  initiated_by: string;
  legacy_sync_status: string;
  legacy_confirmation_code: string;
  created_at: string;
}

export interface Voucher {
  id: string;
  voucher_code: string;
  airline_id?: string | null;
  booking_id: string;
  pnr?: string | null;
  voucher_type: 'MEAL' | 'HOTEL' | 'LOUNGE';
  amount: number;
  currency: string;
  description: string;
  qr_payload: string;
  status: 'ISSUED' | 'REDEEMED' | 'EXPIRED';
  issued_at: string;
  expires_at: string;
  redeemed_at?: string | null;
  merchant_location?: string | null;
}

export interface VoucherEligibility {
  booking_id: string;
  pnr: string;
  eligible: boolean;
  delay_minutes: number;
  flight_status: string;
  eligible_types: Array<'MEAL' | 'HOTEL' | 'LOUNGE'>;
  meal_allowance_inr: number;
  hotel_allowance_inr: number;
  lounge_eligible: boolean;
  reason: string;
}

export interface ConnectionRisk {
  has_connection: boolean;
  connecting_flight_number: string;
  connecting_route: string;
  layover_minutes: number;
  minimum_connect_minutes: number;
  risk_level: string;
  summary: string;
}

export interface BookingDetail {
  id: string;
  pnr: string;
  airline_id: string;
  airline_code: string;
  airline_name: string;
  passenger_name: string;
  passenger_email: string;
  passenger_phone?: string | null;
  loyalty_tier: string;
  seat_number: string;
  cabin_class: string;
  booking_status: string;
  checkin_status: string;
  boarding_status: string;
  recovery_status: string;
  baggage_tag: string;
  baggage_status?: string;
  baggage_location?: string;
  legacy_record_locator: string;
  fare_paid: number;
  booked_flight_source?: string;
  booked_fare_source?: string;
  active_flight: Flight;
  connecting_flight?: Flight | null;
  boarding_pass?: BoardingPass | null;
  vouchers: Voucher[];
  rebooking_history: RebookingHistoryItem[];
  recovery_offers: RecoveryOffer[];
  voucher_eligibility: VoucherEligibility;
  connection_risk?: ConnectionRisk | null;
}

export interface BaggageScanEvent {
  id: string;
  baggage_tag: string;
  pnr: string;
  airline_id?: string | null;
  airline_code?: string | null;
  flight_number: string;
  stage: string;
  location: string;
  airport_code?: string | null;
  terminal?: string | null;
  scanner_id: string;
  notes: string;
  timestamp: string;
  transfer_flight_number?: string | null;
  is_simulated?: boolean;
}

export interface BaggageRecord {
  baggage_tag: string;
  pnr: string;
  airline_id?: string | null;
  airline_code?: string | null;
  passenger_name: string;
  associated_flight: string;
  current_stage: string;
  current_location: string;
  transfer_status: string;
  last_scan: string;
  is_simulated?: boolean;
  events: BaggageScanEvent[];
}

export interface NotificationItem {
  id: string;
  user_id?: string | null;
  airline_id?: string | null;
  booking_id?: string | null;
  flight_id?: string | null;
  audience: string;
  notification_type: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface DisruptionEventItem {
  id: string;
  airline_id: string;
  flight_id: string;
  flight_number?: string | null;
  event_type: string;
  delay_minutes: number;
  reason: string;
  affected_bookings_count: number;
  recovery_triggered: boolean;
  created_at: string;
}

export interface AgentToolTrace {
  tool: string;
  args: Record<string, unknown>;
  result_summary: string;
}

export interface AgentPendingAction {
  action_type: 'REBOOK_FLIGHT' | 'ISSUE_VOUCHER';
  booking_id: string;
  pnr: string;
  target_flight_id?: string | null;
  target_flight_number?: string | null;
  seat_number?: string | null;
  voucher_type?: string | null;
  summary: string;
}

export interface PolicySourceCitation {
  document_id: string;
  document_name: string;
  airline_code: string;
  scope: 'AIRLINE' | 'REGULATORY';
  version: number;
  policy_category: string;
  page_range: string;
  section_heading: string;
  effective_date?: string | null;
  similarity_score: number;
}

export interface PolicyProcessingJob {
  id: string;
  extraction_status: string;
  chunking_status: string;
  embedding_status: string;
  indexing_status: string;
  total_chunks: number;
  embedded_chunks: number;
  retry_count: number;
  error_message?: string | null;
  started_at: string;
  completed_at?: string | null;
}

export interface PolicyChunkPreview {
  id: string;
  chunk_index: number;
  page_range: string;
  section_heading: string;
  chunk_text: string;
  token_estimate: number;
  is_active: boolean;
}

export interface AirlinePolicyDocument {
  id: string;
  airline_id?: string | null;
  airline_code: string;
  scope: 'AIRLINE' | 'REGULATORY' | string;
  document_name: string;
  policy_category: string;
  version: number;
  effective_date?: string | null;
  storage_provider: string;
  storage_path: string;
  file_size_bytes: number;
  page_count: number;
  uploaded_by_user_id: string;
  uploaded_at: string;
  processing_status: string;
  lifecycle_status: string;
  is_active: boolean;
  chunk_count: number;
  embedding_model?: string | null;
  error_message?: string | null;
  latest_job?: PolicyProcessingJob | null;
}

export interface AlternativeFlightCard {
  flight_id?: string | null;
  airline_code?: string | null;
  airline_name: string;
  flight_number: string;
  origin: string;
  destination: string;
  scheduled_departure?: string | null;
  scheduled_arrival?: string | null;
  duration_minutes?: number | null;
  stops: number;
  available_seats?: number | null;
  connection_risk?: string | null;
  recommendation_tier?: string | null;
  is_bookable: boolean;
  is_recommended: boolean;
  source: 'airline_inventory' | 'oag_live';
  notes?: string | null;
}

export interface AssistanceOptionCard {
  voucher_type: 'MEAL' | 'HOTEL' | 'LOUNGE' | 'REFUND' | 'REBOOKING' | 'OTHER';
  title: string;
  eligibility_status: 'CONFIRMED' | 'POLICY_RULE' | 'CONDITIONAL' | 'NOT_ELIGIBLE';
  amount_usd?: number | null;
  condition?: string | null;
  source_citation?: string | null;
  issued_voucher_code?: string | null;
}

export interface BaggageSummaryCard {
  baggage_tag?: string | null;
  status?: string | null;
  current_location?: string | null;
  last_scan_at?: string | null;
  available: boolean;
  warning_message?: string | null;
}

export interface StructuredRecoveryPayload {
  display_mode?: 'none' | 'policy' | 'flight_status' | 'booking' | 'baggage' | 'recovery';
  booking_context?: Record<string, any> | null;
  flight_status?: Record<string, any> | null;
  disruption_summary?: Record<string, any> | null;
  alternative_flights: AlternativeFlightCard[];
  assistance_options: AssistanceOptionCard[];
  baggage_summary?: BaggageSummaryCard | null;
  policy_citations: PolicySourceCitation[];
  partial_warnings: string[];
  recommended_flight_number?: string | null;
}

export type AgentStreamEventType =
  | 'request_started'
  | 'intent_detected'
  | 'node_started'
  | 'node_completed'
  | 'tool_started'
  | 'tool_completed'
  | 'progress_update'
  | 'flight_result'
  | 'policy_result'
  | 'recovery_recommendation'
  | 'approval_required'
  | 'action_completed'
  | 'assistant_token'
  | 'assistant_message_completed'
  | 'request_error';

export interface AgentStreamEvent {
  event: AgentStreamEventType;
  data: Record<string, any>;
}

export interface AgentChatResponse {
  thread_id: string;
  reply: string;
  provider: string;
  model: string;
  mode: 'llm' | 'demo_fallback';
  fallback_reason?: string | null;
  intent: string;
  intents?: string[];
  knowledge_scope?:
    | 'AIRLINE_POLICY'
    | 'CROSS_AIRLINE_COMPARISON'
    | 'GENERAL_TRAVEL'
    | 'BOOKING_OPERATIONS';
  active_airline_code?: string | null;
  active_airline_name?: string | null;
  flight_number?: string | null;
  flight_status?: string | null;
  policy_verified?: boolean;
  policy_sources?: PolicySourceCitation[];
  requires_confirmation: boolean;
  pending_action?: AgentPendingAction | null;
  tool_traces: AgentToolTrace[];
  workflow_nodes: string[];
  structured_response?: StructuredRecoveryPayload | null;
  elapsed_ms?: number | null;
}

export interface OpsOverview {
  airline_id: string;
  airline_code: string;
  airline_name: string;
  total_flights: number;
  total_upcoming_flights: number;
  flights_operating_today: number;
  on_time_flights: number;
  scheduled_flights: number;
  delayed_flights: number;
  cancelled_flights: number;
  passengers_booked: number;
  affected_passengers: number;
  successful_rebookings: number;
  pending_rebookings: number;
  pending_rebooking_requests: number;
  baggage_in_transit: number;
  vouchers_issued: number;
  vouchers_redeemed: number;
  baggage_transfers: number;
  baggage_exceptions: number;
  operational_alerts: number;
}

export interface StaffAffectedPassenger {
  booking_id: string;
  pnr: string;
  airline_id: string;
  airline_code: string;
  passenger_name: string;
  passenger_email: string;
  passenger_phone?: string | null;
  loyalty_tier: string;
  origin_code: string;
  destination_code: string;
  original_flight?: string;
  original_or_active_flight: string;
  alternative_flight?: string | null;
  selected_recovery_option?: string | null;
  rebooking_status?: string;
  recovery_stage_label?: string;
  flight_status: string;
  delay_minutes: number;
  booking_status: string;
  checkin_status: string;
  boarding_status: string;
  recovery_status: string;
  seat_number: string;
  baggage_tag: string;
  voucher_count: number;
  voucher_eligible: boolean;
  rebooking_count: number;
  alternative_flights_count: number;
  pending_offers_count: number;
}

"""Pydantic v2 API schemas for Multi-Airline Air sync AI."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


# ---------------------------------------------------------------------------
# Airlines & Auth
# ---------------------------------------------------------------------------
class AirlineOut(BaseModel):
    id: str
    code: str
    name: str
    alliance: str
    support_phone: str
    support_email: str
    default_terminal: str
    meal_delay_threshold_min: int
    hotel_delay_threshold_min: int
    allow_interline_rebooking: bool
    is_active: bool


class AirlineSettingsUpdateRequest(BaseModel):
    support_phone: str | None = None
    support_email: EmailStr | None = None
    default_terminal: str | None = None
    meal_delay_threshold_min: int | None = Field(default=None, ge=30, le=600)
    hotel_delay_threshold_min: int | None = Field(default=None, ge=60, le=1440)
    allow_interline_rebooking: bool | None = None


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["passenger", "staff"] = "passenger"
    airline_id: str | None = None
    airline_code: str | None = None
    phone: str = "+91-9876543210"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = None
    preferred_seat_type: Literal["Window", "Aisle", "Middle"] | None = None
    meal_preference: str | None = None


class UserSummary(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    airline_id: str | None = None
    airline_code: str | None = None
    airline_name: str | None = None
    loyalty_tier: str | None = None
    frequent_flyer_number: str | None = None
    phone: str | None = None
    preferred_seat_type: str | None = None
    meal_preference: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary


# ---------------------------------------------------------------------------
# Airports & Flights
# ---------------------------------------------------------------------------
class AirportOut(BaseModel):
    code: str
    name: str
    city: str
    country: str
    timezone_name: str
    terminals: str
    lounges: str
    transfer_desk_location: str


class SeatOut(BaseModel):
    id: str
    seat_number: str
    cabin_class: str
    seat_position: str
    is_available: bool


class FlightOut(BaseModel):
    id: str
    flight_number: str
    airline_id: str | None = None
    airline_code: str
    airline_name: str | None = None
    origin_code: str
    origin_city: str | None = None
    destination_code: str
    destination_city: str | None = None
    scheduled_departure: datetime
    scheduled_arrival: datetime
    estimated_departure: datetime
    estimated_arrival: datetime
    status: str
    boarding_status: str = "NOT_STARTED"
    delay_minutes: int
    disruption_reason: str | None = None
    terminal: str | None = None
    gate: str | None = None
    aircraft_type: str | None = None
    stops: int
    base_fare: float
    total_seats: int
    available_seats: int
    duration_minutes: int | None = None
    data_source: str = "SYNTHETIC_DB"
    source_type: str = "STAFF_CREATED"
    source_label: str = "Staff Created Simulation"
    fare_source: str = "SIMULATED_FARE"
    fare_source_label: str = "Simulated Fare"
    is_live_external: bool = False


class AlternativeFlightOut(FlightOut):
    duration_minutes: int
    fare_difference: float
    suitability_score: int
    recommendation_reason: str
    available_seat_numbers: list[str]
    strategy: str | None = None
    included_vouchers: list[str] = []
    data_source: str = "SYNTHETIC_DB"
    is_live_external: bool = False


class FlightCreateRequest(BaseModel):
    flight_number: str = Field(min_length=3, max_length=16)
    airline_code: str | None = None  # Ignored/overridden by staff's airline_id
    origin_code: str = Field(min_length=3, max_length=3)
    destination_code: str = Field(min_length=3, max_length=3)
    scheduled_departure: datetime
    scheduled_arrival: datetime
    terminal: str = "T1"
    gate: str = "A5"
    aircraft_type: str = "Airbus A321neo"
    stops: int = 0
    base_fare: float = Field(default=150.0, gt=0)
    seat_count: int = Field(default=12, ge=4, le=60)


class FlightUpdateRequest(BaseModel):
    scheduled_departure: datetime | None = None
    scheduled_arrival: datetime | None = None
    estimated_departure: datetime | None = None
    estimated_arrival: datetime | None = None
    terminal: str | None = None
    gate: str | None = None
    aircraft_type: str | None = None
    status: Literal["ON_TIME", "BOARDING", "DEPARTED", "LANDED", "DELAYED", "CANCELLED"] | None = None
    boarding_status: Literal[
        "NOT_STARTED", "BOARDING", "FINAL_CALL", "GATE_CLOSED", "DEPARTED", "LANDED"
    ] | None = None
    delay_minutes: int | None = Field(default=None, ge=0, le=1440)
    disruption_reason: str | None = None
    base_fare: float | None = Field(default=None, gt=0)


class FlightDisruptionRequest(BaseModel):
    status: Literal["ON_TIME", "DELAYED", "CANCELLED", "BOARDING", "DEPARTED", "LANDED"]
    delay_minutes: int = Field(default=0, ge=0, le=1440)
    disruption_reason: str | None = None
    estimated_departure: datetime | None = None
    estimated_arrival: datetime | None = None
    gate: str | None = None
    terminal: str | None = None
    available_seats_override: int | None = Field(default=None, ge=0, le=60)
    trigger_recovery: bool = True


# ---------------------------------------------------------------------------
# Bookings, Recovery Offers, Boarding Passes, Vouchers
# ---------------------------------------------------------------------------
class BookingCreateRequest(BaseModel):
    flight_ref: str = "AI204"
    connecting_flight_ref: str | None = None
    seat_number: str | None = None
    check_in_baggage: bool = True


class StaffBookingUpdateRequest(BaseModel):
    checkin_status: Literal["NOT_CHECKED_IN", "CHECKED_IN"] | None = None
    boarding_status: Literal["NOT_BOARDED", "BOARDED"] | None = None
    seat_number: str | None = None
    booking_status: Literal["CONFIRMED", "DISRUPTED", "REBOOKED", "CANCELLED"] | None = None


class RebookRequest(BaseModel):
    booking_id: str
    target_flight_id: str
    seat_number: str | None = None
    reason: str = "Passenger self-service disruption recovery"


class RecoveryOfferOut(BaseModel):
    id: str
    airline_id: str
    booking_id: str
    pnr: str | None = None
    target_flight_ref: str
    target_flight_number: str
    target_airline_code: str
    target_airline_name: str
    strategy: str
    departure_time: datetime
    arrival_time: datetime
    delay_relative_minutes: int
    duration_minutes: int
    connection_details: str
    seats_available: int
    recovery_cost: float
    included_vouchers: list[str]
    suitability_score: int
    recommendation_reason: str
    data_source: str
    status: str
    created_at: datetime
    responded_at: datetime | None = None


class RecoveryOfferRespondRequest(BaseModel):
    decision: Literal["ACCEPT", "DECLINE"]
    seat_number: str | None = None


class BoardingPassOut(BaseModel):
    id: str
    booking_id: str
    pnr: str
    passenger_name: str
    airline_code: str | None = None
    airline_name: str | None = None
    flight_number: str
    origin_code: str
    destination_code: str
    departure_time: datetime
    arrival_time: datetime
    terminal: str
    gate: str
    seat_number: str
    boarding_group: str
    boarding_time: datetime
    qr_payload: str
    is_active: bool
    issued_at: datetime
    simulation_notice: str = ""


class RebookingHistoryOut(BaseModel):
    id: str
    booking_id: str
    from_flight_number: str
    to_flight_number: str
    from_seat: str
    to_seat: str
    fare_difference: float
    reason: str
    initiated_by: str
    legacy_sync_status: str
    legacy_confirmation_code: str
    created_at: datetime


class VoucherOut(BaseModel):
    id: str
    voucher_code: str
    airline_id: str | None = None
    booking_id: str
    pnr: str | None = None
    voucher_type: str
    amount: float
    currency: str
    description: str
    qr_payload: str
    status: str
    issued_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None = None
    merchant_location: str | None = None


class VoucherIssueRequest(BaseModel):
    booking_id: str
    voucher_type: Literal["MEAL", "HOTEL", "LOUNGE"] = "MEAL"
    reason: str | None = None


class VoucherRedeemRequest(BaseModel):
    voucher_code: str
    merchant_location: str = "Airport Terminal Food Court"


class VoucherEligibilityOut(BaseModel):
    booking_id: str
    pnr: str
    eligible: bool
    delay_minutes: int
    flight_status: str
    eligible_types: list[str]
    meal_allowance_inr: float
    hotel_allowance_inr: float
    lounge_eligible: bool
    reason: str


class BookingDetailOut(BaseModel):
    id: str
    pnr: str
    airline_id: str
    airline_code: str
    airline_name: str
    passenger_name: str
    passenger_email: str
    passenger_phone: str | None = None
    loyalty_tier: str
    seat_number: str
    cabin_class: str
    booking_status: str
    checkin_status: str
    boarding_status: str
    recovery_status: str
    baggage_tag: str
    legacy_record_locator: str
    fare_paid: float
    booked_flight_source: str = "STAFF_CREATED"
    booked_fare_source: str = "SIMULATED_FARE"
    active_flight: FlightOut
    connecting_flight: FlightOut | None = None
    boarding_pass: BoardingPassOut | None = None
    vouchers: list[VoucherOut]
    rebooking_history: list[RebookingHistoryOut]
    recovery_offers: list[RecoveryOfferOut] = []
    voucher_eligibility: VoucherEligibilityOut
    connection_risk: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Baggage (MongoDB Atlas events)
# ---------------------------------------------------------------------------
class BaggageScanEventOut(BaseModel):
    id: str
    baggage_tag: str
    pnr: str
    airline_id: str | None = None
    airline_code: str | None = None
    flight_number: str
    stage: str
    location: str
    airport_code: str | None = None
    terminal: str | None = None
    scanner_id: str
    notes: str
    timestamp: str
    transfer_flight_number: str | None = None
    is_simulated: bool = True


class BaggageRecordOut(BaseModel):
    baggage_tag: str
    pnr: str
    airline_id: str | None = None
    airline_code: str | None = None
    passenger_name: str
    associated_flight: str
    current_stage: str
    current_location: str
    transfer_status: str
    last_scan: str
    is_simulated: bool = True
    events: list[BaggageScanEventOut]


class BaggageScanCreateRequest(BaseModel):
    baggage_tag: str
    stage: Literal[
        "NOT_RECEIVED",
        "CHECKED_IN",
        "SECURITY_SCREENING",
        "LOADED",
        "IN_TRANSIT",
        "TRANSFER",
        "ARRIVED",
        "AVAILABLE_FOR_COLLECTION",
        "CAROUSEL",
        "DELAYED",
        "MISROUTED",
        "MISSING",
        "EXCEPTION",
    ]
    location: str = ""
    airport_code: str | None = None
    terminal: str | None = None
    timestamp: str | None = None
    flight_number: str | None = None
    transfer_flight_number: str | None = None
    notes: str = ""
    scanner_id: str = "OPS-SIM-SCANNER-01"


# ---------------------------------------------------------------------------
# Notifications & Disruptions
# ---------------------------------------------------------------------------
class NotificationOut(BaseModel):
    id: str
    user_id: str | None = None
    airline_id: str | None = None
    booking_id: str | None = None
    flight_id: str | None = None
    audience: str
    notification_type: str
    title: str
    message: str
    is_read: bool
    created_at: datetime


class DisruptionEventOut(BaseModel):
    id: str
    airline_id: str
    flight_id: str
    flight_number: str | None = None
    event_type: str
    delay_minutes: int
    reason: str
    affected_bookings_count: int
    recovery_triggered: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# AI Agent
# ---------------------------------------------------------------------------
class AgentChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    booking_id: str | None = None
    thread_id: str | None = None


class AgentConfirmRequest(BaseModel):
    thread_id: str
    approved: bool
    booking_id: str | None = None


class AgentToolTrace(BaseModel):
    tool: str
    args: dict[str, Any]
    result_summary: str


class AgentPendingAction(BaseModel):
    action_type: Literal["REBOOK_FLIGHT", "ISSUE_VOUCHER"]
    booking_id: str
    pnr: str
    target_flight_id: str | None = None
    target_flight_number: str | None = None
    seat_number: str | None = None
    voucher_type: str | None = None
    summary: str


class PolicySourceCitation(BaseModel):
    document_id: str
    document_name: str
    airline_code: str
    scope: Literal["AIRLINE", "REGULATORY"]
    version: int
    policy_category: str
    page_range: str
    section_heading: str
    effective_date: str | None = None
    similarity_score: float


class PolicyProcessingJobOut(BaseModel):
    id: str
    extraction_status: str
    chunking_status: str
    embedding_status: str
    indexing_status: str
    total_chunks: int
    embedded_chunks: int
    retry_count: int
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None


class PolicyChunkPreviewOut(BaseModel):
    id: str
    chunk_index: int
    page_range: str
    section_heading: str
    chunk_text: str
    token_estimate: int
    is_active: bool


class AirlinePolicyDocumentOut(BaseModel):
    id: str
    airline_id: str | None = None
    airline_code: str
    scope: str
    document_name: str
    policy_category: str
    version: int
    effective_date: str | None = None
    storage_provider: str
    storage_path: str
    file_size_bytes: int
    page_count: int
    uploaded_by_user_id: str
    uploaded_at: datetime
    processing_status: str
    lifecycle_status: str
    is_active: bool
    chunk_count: int
    embedding_model: str | None = None
    error_message: str | None = None
    latest_job: PolicyProcessingJobOut | None = None


class AlternativeFlightCard(BaseModel):
    flight_id: str | None = None
    airline_code: str | None = None
    airline_name: str
    flight_number: str
    origin: str
    destination: str
    scheduled_departure: str | None = None
    scheduled_arrival: str | None = None
    duration_minutes: int | None = None
    stops: int = 0
    available_seats: int | None = None
    connection_risk: str | None = None
    recommendation_tier: str | None = None
    is_bookable: bool = True
    is_recommended: bool = False
    source: Literal["airline_inventory", "oag_live"] = "airline_inventory"
    notes: str | None = None


class AssistanceOptionCard(BaseModel):
    voucher_type: Literal["MEAL", "HOTEL", "LOUNGE", "REFUND", "REBOOKING", "OTHER"] = "OTHER"
    title: str
    eligibility_status: Literal["CONFIRMED", "POLICY_RULE", "CONDITIONAL", "NOT_ELIGIBLE"] = "CONDITIONAL"
    amount_usd: float | None = None
    condition: str | None = None
    source_citation: str | None = None
    issued_voucher_code: str | None = None


class BaggageSummaryCard(BaseModel):
    baggage_tag: str | None = None
    status: str | None = None
    current_location: str | None = None
    last_scan_at: str | None = None
    available: bool = True
    warning_message: str | None = None


class StructuredRecoveryPayload(BaseModel):
    display_mode: Literal[
        "none", "policy", "flight_status", "booking", "baggage", "recovery"
    ] = "none"
    booking_context: dict[str, Any] | None = None
    flight_status: dict[str, Any] | None = None
    disruption_summary: dict[str, Any] | None = None
    alternative_flights: list[AlternativeFlightCard] = []
    assistance_options: list[AssistanceOptionCard] = []
    baggage_summary: BaggageSummaryCard | None = None
    policy_citations: list[PolicySourceCitation] = []
    partial_warnings: list[str] = []
    recommended_flight_number: str | None = None


class AgentChatResponse(BaseModel):
    thread_id: str
    reply: str
    provider: str
    model: str
    mode: Literal["llm", "demo_fallback"]
    fallback_reason: str | None = None
    intent: str
    intents: list[str] = []
    knowledge_scope: Literal[
        "AIRLINE_POLICY",
        "CROSS_AIRLINE_COMPARISON",
        "GENERAL_TRAVEL",
        "BOOKING_OPERATIONS",
    ] = "BOOKING_OPERATIONS"
    active_airline_code: str | None = None
    active_airline_name: str | None = None
    flight_number: str | None = None
    flight_status: str | None = None
    policy_verified: bool = False
    policy_sources: list[PolicySourceCitation] = []
    requires_confirmation: bool = False
    pending_action: AgentPendingAction | None = None
    tool_traces: list[AgentToolTrace] = []
    workflow_nodes: list[str] = []
    structured_response: StructuredRecoveryPayload | None = None
    elapsed_ms: int | None = None


# ---------------------------------------------------------------------------
# Operations Overview
# ---------------------------------------------------------------------------
class OpsOverviewOut(BaseModel):
    airline_id: str
    airline_code: str
    airline_name: str
    total_flights: int
    total_upcoming_flights: int
    flights_operating_today: int
    on_time_flights: int
    scheduled_flights: int
    delayed_flights: int
    cancelled_flights: int
    passengers_booked: int
    affected_passengers: int
    successful_rebookings: int
    pending_rebookings: int
    pending_rebooking_requests: int
    baggage_in_transit: int
    vouchers_issued: int
    vouchers_redeemed: int
    baggage_transfers: int
    baggage_exceptions: int
    operational_alerts: int

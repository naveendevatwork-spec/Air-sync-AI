"""LangGraph state schema for the Air sync AI RAG & recovery workflow."""

from __future__ import annotations

from typing import Any, TypedDict


class RecoveryAgentState(TypedDict, total=False):
    # Input context
    thread_id: str
    user_id: str
    user_role: str
    booking_id: str | None
    user_message: str
    approval_decision: bool | None

    # Retrieved authoritative data & conversational context
    intent: str
    intents: list[str]
    is_hypothetical: bool
    conversation_history: list[dict[str, str]]
    prior_intent: str | None
    prior_flight_status: dict[str, Any] | None
    prior_passenger_context: dict[str, Any] | None
    context_cached_at: float | None
    knowledge_scope: str
    has_active_booking: bool
    all_bookings_summary: list[dict[str, Any]]
    passenger_context: dict[str, Any] | None
    flight_status: dict[str, Any] | None
    disruption_assessment: dict[str, Any] | None
    alternative_flights: list[dict[str, Any]]
    near_flights: list[dict[str, Any]]
    near_route: str | None
    oag_master_data: dict[str, Any] | None
    connection_risk: dict[str, Any] | None
    voucher_eligibility: dict[str, Any] | None
    baggage_status: dict[str, Any] | None
    airport_info: dict[str, Any] | None
    rebooking_history: list[dict[str, Any]]

    # Airline-specific RAG policy retrieval
    policy_verified: bool
    policy_chunks: list[dict[str, Any]]
    regulatory_chunks: list[dict[str, Any]]
    policy_sources: list[dict[str, Any]]
    policy_retrieval_error: str | None

    # Workflow control & traces
    tool_traces: list[dict[str, Any]]
    workflow_nodes: list[str]
    pending_action: dict[str, Any] | None
    requires_confirmation: bool
    execution_result: dict[str, Any] | None
    verification_result: dict[str, Any] | None
    seat_details: dict[str, Any] | None
    partial_warnings: list[str]
    structured_response: dict[str, Any] | None
    latency_ms: int | None
    stream_tokens: bool

    # Output
    reply: str
    provider: str
    model: str
    mode: str
    fallback_reason: str | None

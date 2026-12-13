"""Compiled intent-aware conditional & parallel LangGraph state machine with SSE streaming."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

from app.agent.nodes import (
    RECOVERY_INTENTS,
    baggage_only_node,
    connection_risk_only_node,
    detect_intent_node,
    disruption_assessment_node,
    execute_and_verify_node,
    flight_status_node,
    passenger_context_node,
    policy_and_context_parallel_node,
    recommendation_and_approval_node,
    recovery_parallel_research_node,
    seats_and_connection_node,
    status_and_booking_node,
)
from app.agent.state import RecoveryAgentState
from app.agent.tools import AgentBackendToolbox
from app.models.entities import User
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session


class ThreadMemoryStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._threads: dict[str, dict[str, Any]] = {}

    def get(self, thread_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._threads.get(thread_id)

    def save(self, thread_id: str, state: dict[str, Any]) -> None:
        with self._lock:
            self._threads[thread_id] = state


thread_store = ThreadMemoryStore()


def build_recovery_graph(toolbox: AgentBackendToolbox):
    graph = StateGraph(RecoveryAgentState)

    graph.add_node("intent_detection", lambda s: detect_intent_node(s, toolbox))
    graph.add_node("passenger_context_retrieval", lambda s: passenger_context_node(s, toolbox))

    # Intent-specific selective tool paths
    graph.add_node("status_and_booking", lambda s: status_and_booking_node(s, toolbox))
    graph.add_node("baggage_only", lambda s: baggage_only_node(s, toolbox))
    graph.add_node("policy_and_context_parallel", lambda s: policy_and_context_parallel_node(s, toolbox))
    graph.add_node("connection_risk_only", lambda s: connection_risk_only_node(s, toolbox))

    # Full disruption & recovery path (only executed when recovery/rebooking/alternatives needed)
    graph.add_node("flight_status_retrieval", lambda s: flight_status_node(s, toolbox))
    graph.add_node("disruption_assessment", lambda s: disruption_assessment_node(s, toolbox))
    graph.add_node("recovery_parallel_research", lambda s: recovery_parallel_research_node(s, toolbox))
    graph.add_node("seats_and_connection_analysis", lambda s: seats_and_connection_node(s, toolbox))

    # Shared synthesis & execution
    graph.add_node("recommendation_and_approval", lambda s: recommendation_and_approval_node(s, toolbox))
    graph.add_node("action_execution_and_verify", lambda s: execute_and_verify_node(s, toolbox))

    def route_after_intent(state: RecoveryAgentState) -> str:
        intent = state.get("intent")
        if intent in {"CONFIRM_ACTION", "DECLINE_ACTION"} and state.get("pending_action"):
            return "execute"
        if intent == "GENERAL_TRAVEL_QUESTION":
            return "general"
        return "fetch_passenger"

    def route_after_passenger(state: RecoveryAgentState) -> str:
        intents = set(state.get("intents") or [])
        if intents & RECOVERY_INTENTS:
            return "recovery"
        if "BAGGAGE_STATUS_QUERY" in intents:
            return "baggage"
        if intents & {"AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}:
            return "policy"
        if "CONNECTION_RISK_QUERY" in intents:
            return "connection_risk"
        return "status_or_booking"

    def route_after_connection_risk(state: RecoveryAgentState) -> str:
        conn = state.get("connection_risk") or {}
        if conn.get("risk_level") in {"HIGH", "CRITICAL"}:
            return "escalate_recovery"
        return "respond"

    graph.add_edge(START, "intent_detection")
    graph.add_conditional_edges(
        "intent_detection",
        route_after_intent,
        {
            "execute": "action_execution_and_verify",
            "general": "recommendation_and_approval",
            "fetch_passenger": "passenger_context_retrieval",
        },
    )
    graph.add_conditional_edges(
        "passenger_context_retrieval",
        route_after_passenger,
        {
            "recovery": "flight_status_retrieval",
            "policy": "policy_and_context_parallel",
            "baggage": "baggage_only",
            "connection_risk": "connection_risk_only",
            "status_or_booking": "status_and_booking",
        },
    )

    graph.add_edge("status_and_booking", "recommendation_and_approval")
    graph.add_edge("baggage_only", "recommendation_and_approval")
    graph.add_edge("policy_and_context_parallel", "recommendation_and_approval")
    graph.add_conditional_edges(
        "connection_risk_only",
        route_after_connection_risk,
        {
            "escalate_recovery": "flight_status_retrieval",
            "respond": "recommendation_and_approval",
        },
    )

    graph.add_edge("flight_status_retrieval", "disruption_assessment")
    graph.add_edge("disruption_assessment", "recovery_parallel_research")
    graph.add_edge("recovery_parallel_research", "seats_and_connection_analysis")
    graph.add_edge("seats_and_connection_analysis", "recommendation_and_approval")

    graph.add_edge("recommendation_and_approval", END)
    graph.add_edge("action_execution_and_verify", END)

    return graph.compile()


def run_agent_turn(
    *,
    db: Session,
    user: User,
    message: str,
    booking_id: str | None = None,
    thread_id: str | None = None,
    approval_decision: bool | None = None,
    event_sink: Callable[[str, dict[str, Any]], None] | None = None,
    stream_tokens: bool = False,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    tid = thread_id or str(uuid.uuid4())
    prior = thread_store.get(tid) or {}

    initial_state: RecoveryAgentState = {
        "thread_id": tid,
        "user_id": user.id,
        "user_role": user.role,
        "booking_id": booking_id or prior.get("booking_id"),
        "user_message": message,
        "approval_decision": approval_decision,
        "pending_action": prior.get("pending_action"),
        "conversation_history": prior.get("conversation_history", []),
        "prior_intent": prior.get("prior_intent"),
        "prior_flight_status": prior.get("prior_flight_status"),
        "prior_passenger_context": prior.get("prior_passenger_context"),
        "context_cached_at": prior.get("context_cached_at"),
        "tool_traces": [],
        "workflow_nodes": ["user_input"],
        "partial_warnings": [],
        "stream_tokens": stream_tokens,
    }

    toolbox = AgentBackendToolbox(db, user, event_sink=event_sink)
    compiled = build_recovery_graph(toolbox)
    result = compiled.invoke(initial_state)
    result["workflow_nodes"] = [*result.get("workflow_nodes", []), "passenger_response"]
    result["latency_ms"] = int((time.perf_counter() - t0) * 1000)

    updated_history = [
        *(prior.get("conversation_history") or []),
        {"role": "user", "content": message[:240]},
        {"role": "assistant", "content": (result.get("reply") or "")[:320]},
    ][-6:]

    thread_store.save(
        tid,
        {
            "booking_id": result.get("booking_id") or prior.get("booking_id"),
            "pending_action": result.get("pending_action"),
            "conversation_history": updated_history,
            "prior_intent": result.get("intent"),
            "prior_flight_status": result.get("flight_status") or prior.get("prior_flight_status"),
            "prior_passenger_context": result.get("passenger_context") or prior.get("prior_passenger_context"),
            "context_cached_at": result.get("context_cached_at") or prior.get("context_cached_at") or time.time(),
        },
    )
    return result

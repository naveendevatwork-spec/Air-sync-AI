"""Intent-aware, parallel LangGraph workflow nodes with selective tool execution and SSE streaming."""

from __future__ import annotations

import hashlib
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from app.agent.prompts import SYSTEM_PROMPT, build_compact_prompt
from app.agent.providers import (
    LLMUpstreamError,
    StructuredAssistantOutput,
    llm_provider_manager,
)
from app.agent.state import RecoveryAgentState
from app.agent.tools import AgentBackendToolbox
from app.integrations.mongodb_store import BaggageStoreUnavailableError
from app.integrations.redis_cache import cache_manager
from app.monitoring.metrics import metrics_recorder

logger = logging.getLogger(__name__)

_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")

RECOVERY_INTENTS = {
    "DELAY_RECOVERY",
    "CANCELLATION_RECOVERY",
    "ALTERNATIVE_FLIGHT_SEARCH",
    "REBOOKING_REQUEST",
}

NODE_LABELS: dict[str, str] = {
    "intent_detection": "Understanding your request",
    "passenger_context_retrieval": "Verifying passenger booking and PNR",
    "status_and_booking": "Checking live flight status and booking details",
    "baggage_only": "Checking live baggage tracking status",
    "policy_and_context_parallel": "Retrieving official airline policy and conditions",
    "connection_risk_only": "Assessing connecting flight risks",
    "flight_status_retrieval": "Checking live flight status",
    "disruption_assessment": "Assessing flight disruption severity",
    "recovery_parallel_research": "Searching alternative flights and evaluating airline assistance",
    "seats_and_connection_analysis": "Checking seat availability and connection risks",
    "recommendation_and_approval": "Preparing your response",
    "action_execution_and_verify": "Executing confirmed booking update",
}

TOOL_LABELS: dict[str, str] = {
    "get_passenger_booking": "Verifying your booking and PNR",
    "get_flight_status": "Checking live flight status",
    "get_airport_information": "Checking terminal and gate details",
    "search_alternative_flights": "Searching alternative flights",
    "search_near_flights": "Checking live schedules via OAG",
    "get_oag_master_data": "Checking airport reference data",
    "get_available_seats": "Checking seat availability",
    "calculate_connection_risk": "Assessing connecting flight risks",
    "check_voucher_eligibility": "Evaluating meal, lounge, and hotel assistance",
    "get_baggage_status": "Checking baggage tracking status",
    "search_airline_policies": "Retrieving official airline policy",
    "llm_generation": "Generating AI response",
    "rebook_flight": "Confirming simulated rebooking and legacy sync",
    "issue_voucher": "Issuing recovery voucher",
}


def _strip_emojis(text: str) -> str:
    return _EMOJI_RE.sub("", text)


def _record_node(state: RecoveryAgentState, name: str) -> list[str]:
    nodes = list(state.get("workflow_nodes", []))
    if name not in nodes:
        nodes.append(name)
    return nodes


def _make_trace(tool_name: str, args: dict[str, Any], summary: str, ok: bool = True) -> dict[str, Any]:
    metrics_recorder.record_agent_tool(tool_name, ok)
    return {"tool": tool_name, "args": args, "result_summary": summary}


def _emit_node_start(toolbox: AgentBackendToolbox, node: str) -> float:
    toolbox.emit(
        "node_started",
        {
            "node": node,
            "label": NODE_LABELS.get(node, node.replace("_", " ").title()),
            "status": "running",
        },
    )
    return time.perf_counter()


def _emit_node_done(
    toolbox: AgentBackendToolbox,
    node: str,
    t0: float,
    *,
    status: str = "completed",
    detail: str | None = None,
) -> None:
    toolbox.emit(
        "node_completed",
        {
            "node": node,
            "label": NODE_LABELS.get(node, node.replace("_", " ").title()),
            "status": status,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
            "detail": detail,
        },
    )


def _emit_tool_start(toolbox: AgentBackendToolbox, tool_name: str) -> float:
    toolbox.emit(
        "tool_started",
        {
            "tool": tool_name,
            "label": TOOL_LABELS.get(tool_name, tool_name.replace("_", " ")),
            "status": "running",
        },
    )
    return time.perf_counter()


def _emit_tool_done(
    toolbox: AgentBackendToolbox,
    tool_name: str,
    t0: float,
    *,
    status: str = "completed",
    detail: str | None = None,
) -> None:
    toolbox.emit(
        "tool_completed",
        {
            "tool": tool_name,
            "label": TOOL_LABELS.get(tool_name, tool_name.replace("_", " ")),
            "status": status,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
            "detail": detail,
        },
    )


_TYPO_MAP: tuple[tuple[str, str], ...] = (
    (r"\bbenifits?\b", "benefits"),
    (r"\bbenfits?\b", "benefits"),
    (r"\bcancelations?\b", "cancellation"),
    (r"\b(?:canceld|cancled|cncl)\b", "cancelled"),
    (r"\b(?:delaid|deleyed)\b", "delayed"),
    (r"\bcompansation\b", "compensation"),
    (r"\bcompenstion\b", "compensation"),
    (r"\beligble\b", "eligible"),
    (r"\beligibilty\b", "eligibility"),
    (r"\bvocher\b", "voucher"),
    (r"\bvouchr\b", "voucher"),
    (r"\bbagage\b", "baggage"),
    (r"\blugage\b", "luggage"),
    (r"\bpolcy\b", "policy"),
    (r"\bpolicie\b", "policy"),
    (r"\brebookin\b", "rebooking"),
    (r"\brebok\b", "rebook"),
)


def _normalize_intent_text(raw_message: str) -> str:
    txt = (raw_message or "").lower().strip()
    for pat, repl in _TYPO_MAP:
        txt = re.sub(pat, repl, txt)
    return txt


def _classify_intents(
    raw_message: str,
    approval_decision: bool | None,
    has_pending_action: bool,
    prior_flight_status: dict[str, Any] | None,
) -> tuple[str, list[str]]:
    msg = _normalize_intent_text(raw_message)

    # 1. Explicit approval / rejection turns when a pending action is awaiting consent
    if has_pending_action:
        if approval_decision is True or any(
            w in msg for w in ("confirm", "yes, rebook", "approve", "go ahead", "proceed")
        ):
            return "CONFIRM_ACTION", ["CONFIRM_ACTION"]
        if approval_decision is False or any(
            w in msg for w in ("cancel action", "no, keep", "reject", "never mind", "decline")
        ):
            return "DECLINE_ACTION", ["DECLINE_ACTION"]

    # 2. Conversational open follow-ups grounded in prior flight context (short, topic-less prompts only)
    follow_up_phrases = (
        "what should i do next",
        "what should i do",
        "what do i do now",
        "what are my options",
        "what next",
        "how do i proceed",
        "tell me what to do",
    )
    topic_terms = (
        "bag",
        "baggage",
        "luggage",
        "suitcase",
        "refund",
        "meal",
        "hotel",
        "lounge",
        "voucher",
        "cancel",
        "cancelled",
        "canceled",
        "delay",
        "delayed",
        "rebook",
        "policy",
        "rules",
        "gate",
        "terminal",
    )
    if (
        len(msg.split()) <= 8
        and not any(t in msg for t in topic_terms)
        and any(p in msg for p in follow_up_phrases)
    ):
        pf = prior_flight_status or {}
        p_status = (pf.get("status") or "").upper()
        p_delay = int(pf.get("delay_minutes") or 0)
        if p_status == "CANCELLED":
            intents = ["CANCELLATION_RECOVERY", "ALTERNATIVE_FLIGHT_SEARCH", "VOUCHER_AND_ASSISTANCE_QUERY"]
            return "MULTI_INTENT_QUERY", intents
        if p_status == "DELAYED" or p_delay >= 60:
            intents = ["DELAY_RECOVERY", "ALTERNATIVE_FLIGHT_SEARCH", "VOUCHER_AND_ASSISTANCE_QUERY"]
            return "MULTI_INTENT_QUERY", intents
        return "MULTI_INTENT_QUERY", ["FLIGHT_STATUS_QUERY", "PASSENGER_BOOKING_QUERY"]

    # 3. General non-operational travel questions
    general_travel_phrases = (
        "best time to visit",
        "how should i pack",
        "what to pack",
        "difference between a direct flight and a connecting flight",
        "difference between direct and connecting",
        "places to visit",
        "jet lag",
        "travel tips",
        "weather in",
        "things to do",
    )
    booking_or_airline_terms = (
        "my booking",
        "my flight",
        "pnr",
        "my trip",
        "air india",
        "indigo",
        "akasa",
        "spicejet",
        "emirates",
        "policy",
        "compensation",
        "refund",
        "voucher",
        "baggage",
    )
    if any(p in msg for p in general_travel_phrases) and not any(
        t in msg for t in booking_or_airline_terms
    ):
        return "GENERAL_TRAVEL_QUESTION", ["GENERAL_TRAVEL_QUESTION"]

    # 4. Multi-signal feature extraction
    intents: list[str] = []

    has_bag_word = any(w in msg for w in ("bag", "baggage", "luggage", "suitcase", "baggage tag"))
    is_baggage_incident = has_bag_word and any(
        w in msg
        for w in (
            "not arrived",
            "has not arrived",
            "hasn't arrived",
            "did not arrive",
            "didn't arrive",
            "missing",
            "lost",
            "damaged",
            "what should i do",
            "claim",
            "pir",
            "where is",
            "track",
        )
    )
    is_baggage_guidance_policy = has_bag_word and any(
        w in msg
        for w in (
            "not arrived",
            "has not arrived",
            "hasn't arrived",
            "did not arrive",
            "didn't arrive",
            "missing",
            "lost",
            "damaged",
            "what should i do",
            "claim",
            "pir",
        )
    )

    is_hypothetical = any(
        w in msg
        for w in (
            "what if",
            "if my flight",
            "if it gets",
            "if it is",
            "if flight",
            "if the airline",
            "in case my flight",
            "in case of",
            "suppose",
        )
    )

    is_policy_question = (
        is_baggage_guidance_policy
        or any(
            w in msg
            for w in (
                "policy",
                "policies",
                "rules",
                "dgca",
                "compare",
                "instead of rebooking",
                "refund instead",
                "refund",
                "allowance",
                "provide meals",
                "if my flight",
                "if flight",
                "if the airline",
                "if it gets",
                "if it is",
                "in case my flight",
                "what if",
                "when my flight is delayed",
                "when my flight is cancelled",
                "when delayed",
                "when cancelled",
                "am i eligible",
                "how much baggage",
                "baggage can i carry",
                "carry on",
                "luggage weight",
                "rights",
            )
        )
        or (
            any(w in msg for w in ("benefit", "benefits", "entitle", "compensation", "perks", "facilities"))
            and (is_hypothetical or not any(w in msg for w in ("earliest alternative", "rebook", "switch me")))
        )
    )

    is_voucher_assist = any(
        w in msg
        for w in (
            "voucher",
            "meal",
            "meals",
            "hotel",
            "lounge",
            "food",
            "accommodation",
            "refreshment",
            "assistance",
            "benefit",
            "benefits",
            "perks",
            "facilities",
            "eligible",
            "entitle",
            "compensation",
        )
    )

    is_baggage_policy = has_bag_word and any(
        w in msg for w in ("carry", "allowance", "weight", "kg", "limit", "fee", "policy", "rules", "how much")
    )
    is_baggage_tracking = is_baggage_incident or (has_bag_word and not is_baggage_policy and not is_policy_question)

    is_connection_risk = any(
        w in msg for w in ("connecting", "connection", "layover", "onward", "miss my", "missed my")
    ) and "difference between" not in msg

    is_rebook_request = any(
        w in msg
        for w in (
            "rebook",
            "rebooking",
            "switch flight",
            "switch me",
            "book me on",
            "move me to",
            "change my flight",
        )
    ) and not any(
        p in msg
        for p in ("instead of rebooking", "refund instead", "cancellation policy", "rebooking policy", "compare")
    )

    is_alt_search = any(
        w in msg
        for w in (
            "alternative",
            "alternatives",
            "earliest",
            "another flight",
            "other flight",
            "next flight",
            "near flight",
            "nearest",
            "nearby",
            "oag",
            "live flight",
            "flights from",
            "connections to",
        )
    )

    # Status questions ("Is my flight delayed?", "What is the current status of AI509?", "Is AI204 on time?")
    # must NOT be mistaken for disruption recovery!
    is_explicit_status_question = any(
        p in msg
        for p in (
            "is my flight delayed",
            "is my flight cancelled",
            "is my flight on time",
            "has my flight been delayed",
            "has my flight been cancelled",
            "flight status",
            "current status",
            "status of my flight",
            "is it delayed",
            "is it cancelled",
            "what gate",
            "which gate",
            "departure gate",
            "which terminal",
            "what terminal",
            "departure time",
            "arrival time",
            "boarding time",
            "on time",
        )
    ) or bool(
        re.search(
            r"\bis\s+(?:my\s+(?:flight\s+)?)?[a-z0-9]{2}\d{3,4}\s+(delayed|cancelled|on time)\b|\bstatus\s+of\s+(?:flight\s+)?[a-z0-9]{2}\d{3,4}\b",
            msg,
        )
    )

    is_cancelled_recovery = (
        ("cancelled" in msg or "canceled" in msg)
        and not is_policy_question
        and not is_explicit_status_question
        and (
            is_rebook_request
            or is_alt_search
            or any(w in msg for w in ("what can i do", "help", "recover", "options", "stranded", "now what"))
        )
    )

    # Pure assistance questions like "My flight is delayed. Can I get a hotel?" check policy + vouchers,
    # without running wasteful alternative flight / OAG lookups unless recovery/alternatives were requested.
    is_pure_assistance_on_delay = is_voucher_assist and not (
        is_rebook_request
        or is_alt_search
        or any(w in msg for w in ("what can i do", "help me", "recover", "options", "stranded"))
    )

    is_delay_recovery = (
        ("delay" in msg or "delayed" in msg or "disrupt" in msg)
        and not is_policy_question
        and not is_explicit_status_question
        and not is_pure_assistance_on_delay
        and (
            is_rebook_request
            or is_alt_search
            or "delayed by" in msg
            or "my flight is delayed" in msg
            or "flight has been delayed" in msg
            or any(w in msg for w in ("what can i do", "help me", "recover", "options", "stranded"))
        )
    )

    is_booking_query = any(
        w in msg
        for w in (
            "my booking",
            "my pnr",
            "pnr",
            "my seat",
            "booking details",
            "my ticket",
            "my trip",
            "check-in",
            "checkin",
            "boarding pass",
        )
    ) and not (is_policy_question or is_rebook_request or is_alt_search or is_delay_recovery or is_cancelled_recovery)

    # Assemble multi-intent list in logical order
    if is_cancelled_recovery:
        intents.append("CANCELLATION_RECOVERY")
    if is_delay_recovery:
        intents.append("DELAY_RECOVERY")
    if is_rebook_request:
        intents.append("REBOOKING_REQUEST")
    if is_alt_search:
        intents.append("ALTERNATIVE_FLIGHT_SEARCH")
    if is_explicit_status_question and not (is_delay_recovery or is_cancelled_recovery):
        intents.append("FLIGHT_STATUS_QUERY")
    if is_booking_query and not intents:
        intents.append("PASSENGER_BOOKING_QUERY")
    if is_policy_question:
        intents.append("AIRLINE_POLICY_QUERY")
    if is_voucher_assist and not (
        intents == ["AIRLINE_POLICY_QUERY"] and "refund" in msg
    ):
        if "VOUCHER_AND_ASSISTANCE_QUERY" not in intents:
            # Pure policy questions like "Does IndiGo provide meals during a long delay?" carry both
            if any(w in msg for w in ("meal", "meals", "hotel", "lounge", "voucher", "assistance", "eligible", "benefit", "benefits", "food")):
                if "AIRLINE_POLICY_QUERY" not in intents and not (is_delay_recovery or is_cancelled_recovery):
                    intents.append("AIRLINE_POLICY_QUERY")
                intents.append("VOUCHER_AND_ASSISTANCE_QUERY")
    if is_baggage_tracking:
        intents.append("BAGGAGE_STATUS_QUERY")
    if is_connection_risk:
        intents.append("CONNECTION_RISK_QUERY")

    # Fallback if none matched cleanly
    if not intents:
        if any(w in msg for w in ("status", "gate", "terminal", "flight", "schedule")):
            intents.append("FLIGHT_STATUS_QUERY")
        else:
            intents.append("PASSENGER_BOOKING_QUERY")

    # Deduplicate preserving order
    deduped = list(dict.fromkeys(intents))
    primary = deduped[0] if len(deduped) == 1 else "MULTI_INTENT_QUERY"
    return primary, deduped


def _has_hypothetical_framing(raw_message: str) -> bool:
    msg = (raw_message or "").lower()
    return any(
        w in msg
        for w in (
            "what if",
            "if my flight",
            "if it gets",
            "if it is",
            "if flight",
            "if the airline",
            "in case my flight",
            "in case of",
            "suppose",
        )
    )


def detect_intent_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox | None = None
) -> dict[str, Any]:
    t0 = _emit_node_start(toolbox, "intent_detection") if toolbox else time.perf_counter()
    raw_msg = state.get("user_message") or ""
    primary_intent, intents = _classify_intents(
        raw_message=raw_msg,
        approval_decision=state.get("approval_decision"),
        has_pending_action=bool(state.get("pending_action")),
        prior_flight_status=state.get("prior_flight_status"),
    )
    is_hyp = _has_hypothetical_framing(raw_msg)

    if toolbox:
        toolbox.emit("intent_detected", {"intent": primary_intent, "intents": intents})
        _emit_node_done(toolbox, "intent_detection", t0, detail=", ".join(intents))

    return {
        "intent": primary_intent,
        "intents": intents,
        "is_hypothetical": is_hyp,
        "workflow_nodes": _record_node(state, "intent_detection"),
    }


def passenger_context_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    t0 = _emit_node_start(toolbox, "passenger_context_retrieval")
    tool_t0 = _emit_tool_start(toolbox, "get_passenger_booking")

    intents = set(state.get("intents") or [])
    prior_ctx = state.get("prior_passenger_context")
    cached_at = state.get("context_cached_at") or 0.0
    requested_bid = state.get("booking_id")
    msg_low = (state.get("user_message") or "").lower()

    # Reuse recent verified booking context (<45s) for conversational follow-ups unless refresh requested
    needs_fresh_booking = bool(intents & {"PASSENGER_BOOKING_QUERY", "REBOOKING_REQUEST"})
    can_reuse_cache = (
        prior_ctx is not None
        and (time.time() - cached_at) < 45.0
        and not needs_fresh_booking
        and (not requested_bid or requested_bid == prior_ctx.get("id"))
        and not re.search(r"\b[a-z0-9]{6}\b|\b[a-z0-9]{2}\d{3,4}\b", msg_low)
    )

    if can_reuse_cache and prior_ctx is not None:
        detail = (
            f"Using session context: PNR {prior_ctx['pnr']} ({prior_ctx['airline_code']}) on "
            f"{prior_ctx['active_flight']['flight_number']}"
        )
        _emit_tool_done(toolbox, "get_passenger_booking", tool_t0, detail=detail)
        _emit_node_done(toolbox, "passenger_context_retrieval", t0, detail=detail)
        return {
            "has_active_booking": True,
            "booking_id": prior_ctx["id"],
            "passenger_context": prior_ctx,
            "rebooking_history": prior_ctx.get("rebooking_history", []),
            "workflow_nodes": _record_node(state, "passenger_context_retrieval"),
        }

    booking, summary = toolbox.try_get_passenger_booking(
        requested_bid,
        hint_message=state.get("user_message") or "",
    )
    if not booking:
        _emit_tool_done(toolbox, "get_passenger_booking", tool_t0, detail="No active booking found")
        _emit_node_done(toolbox, "passenger_context_retrieval", t0, detail="No active booking")
        return {
            "has_active_booking": False,
            "all_bookings_summary": summary,
            "passenger_context": None,
            "rebooking_history": [],
            "workflow_nodes": _record_node(state, "passenger_context_retrieval"),
        }

    detail = (
        f"PNR {booking['pnr']} ({booking['airline_code']}) on "
        f"{booking['active_flight']['flight_number']} (Seat {booking['seat_number']})"
    )
    _emit_tool_done(toolbox, "get_passenger_booking", tool_t0, detail=detail)
    _emit_node_done(toolbox, "passenger_context_retrieval", t0, detail=detail)
    traces = [
        *state.get("tool_traces", []),
        _make_trace("get_passenger_booking", {"booking_id": booking["id"]}, detail),
    ]
    return {
        "has_active_booking": True,
        "all_bookings_summary": summary,
        "booking_id": booking["id"],
        "passenger_context": booking,
        "prior_passenger_context": booking,
        "context_cached_at": time.time(),
        "rebooking_history": booking.get("rebooking_history", []),
        "tool_traces": traces,
        "workflow_nodes": _record_node(state, "passenger_context_retrieval"),
    }


def _assess_disruption(flight: dict[str, Any] | None) -> dict[str, Any] | None:
    if not flight:
        return None
    delay = flight["delay_minutes"]
    status = flight["status"]
    if status == "CANCELLED":
        severity = "CRITICAL"
        summary = (
            f"Flight {flight['flight_number']} is CANCELLED. "
            "Immediate rebooking and hotel/meal assistance recommended."
        )
    elif delay >= 180:
        severity = "HIGH"
        summary = (
            f"Flight {flight['flight_number']} is delayed by {delay} minutes (3+ hours). "
            "Alternative rebooking and meal/hotel assistance recommended."
        )
    elif delay >= 60:
        severity = "MODERATE"
        summary = (
            f"Flight {flight['flight_number']} is delayed by {delay} minutes. "
            "Meal assistance and alternative checks advised."
        )
    else:
        severity = "LOW"
        summary = f"Flight {flight['flight_number']} is currently {status}."

    return {
        "severity": severity,
        "status": status,
        "delay_minutes": delay,
        "summary": summary,
    }


def _fetch_flight_and_airport(
    toolbox: AgentBackendToolbox, fn: str, origin_code: str, include_airport: bool
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    def _get_flight() -> dict[str, Any]:
        t = _emit_tool_start(toolbox, "get_flight_status")
        with toolbox.scoped_thread_session() as tb:
            res = tb.get_flight_status(fn)
        _emit_tool_done(
            toolbox,
            "get_flight_status",
            t,
            detail=f"{fn} {res['status']} ({res['delay_minutes']}m delay)",
        )
        return res

    def _get_airport() -> dict[str, Any] | None:
        if not include_airport:
            return None
        t = _emit_tool_start(toolbox, "get_airport_information")
        with toolbox.scoped_thread_session() as tb:
            res = tb.get_airport_information(origin_code)
        _emit_tool_done(toolbox, "get_airport_information", t, detail=origin_code)
        return res

    if not include_airport:
        return _get_flight(), None

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_fut = pool.submit(_get_flight)
        a_fut = pool.submit(_get_airport)
        return f_fut.result(), a_fut.result()


def _extract_mentioned_flight_number(raw_message: str) -> str | None:
    match = re.search(r"\b([a-z0-9]{2}\d{3,4})\b", (raw_message or "").lower())
    return match.group(1).upper() if match else None


def status_and_booking_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    """Selective execution for FLIGHT_STATUS_QUERY and PASSENGER_BOOKING_QUERY (no OAG/recovery/RAG)."""
    t0 = _emit_node_start(toolbox, "status_and_booking")
    booking = state.get("passenger_context")
    intents = set(state.get("intents") or [])
    requested_fn = _extract_mentioned_flight_number(state.get("user_message") or "")

    if not state.get("has_active_booking") and not requested_fn:
        _emit_node_done(toolbox, "status_and_booking", t0, detail="No active booking")
        return {
            "flight_status": None,
            "disruption_assessment": None,
            "airport_info": None,
            "workflow_nodes": _record_node(state, "status_and_booking"),
        }

    fn = requested_fn or (booking["active_flight"]["flight_number"] if booking else None)
    origin_code = booking["active_flight"]["origin_code"] if booking else ""
    include_airport = "FLIGHT_STATUS_QUERY" in intents and bool(origin_code)

    try:
        assert fn is not None
        flight, origin_info = _fetch_flight_and_airport(toolbox, fn, origin_code, include_airport)
    except ValueError:
        if booking:
            fn = booking["active_flight"]["flight_number"]
            flight, origin_info = _fetch_flight_and_airport(toolbox, fn, origin_code, include_airport)
        else:
            _emit_node_done(toolbox, "status_and_booking", t0, status="warning", detail=f"Flight {fn} not found")
            return {
                "flight_status": None,
                "disruption_assessment": None,
                "airport_info": None,
                "partial_warnings": [*state.get("partial_warnings", []), f"Flight {fn} not found in live flight DB."],
                "workflow_nodes": _record_node(state, "status_and_booking"),
            }

    assessment = _assess_disruption(flight)
    toolbox.emit("flight_result", {"flight_status": flight, "airport_info": origin_info})

    traces = [
        *state.get("tool_traces", []),
        _make_trace(
            "get_flight_status",
            {"flight_number": fn},
            f"{fn} status={flight['status']}, delay={flight['delay_minutes']}m, gate={flight['gate']}",
        ),
    ]
    if origin_info is not None:
        traces.append(
            _make_trace(
                "get_airport_information",
                {"airport_code": origin_code},
                f"{origin_code} terminal/desk checked",
            )
        )

    _emit_node_done(toolbox, "status_and_booking", t0, detail=f"{fn} {flight['status']}")
    return {
        "flight_status": flight,
        "airport_info": origin_info,
        "disruption_assessment": assessment,
        "knowledge_scope": "BOOKING_OPERATIONS",
        "tool_traces": traces,
        "workflow_nodes": [*_record_node(state, "flight_status_retrieval"), "status_and_booking"],
    }


def baggage_only_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    """Selective execution for BAGGAGE_STATUS_QUERY (+ optional parallel policy guidance, no OAG)."""
    t0 = _emit_node_start(toolbox, "baggage_only")
    booking = state.get("passenger_context")
    has_booking = bool(state.get("has_active_booking") and booking)
    intents = set(state.get("intents") or [])
    needs_policy = "AIRLINE_POLICY_QUERY" in intents
    query = state.get("user_message") or ""
    booked_code = booking.get("airline_code") if booking else None

    if not has_booking and not needs_policy:
        _emit_node_done(toolbox, "baggage_only", t0, detail="No booking")
        return {
            "baggage_status": None,
            "workflow_nodes": _record_node(state, "baggage_only"),
        }

    warnings = list(state.get("partial_warnings", []))
    traces = list(state.get("tool_traces", []))

    def _fetch_baggage() -> tuple[dict[str, Any] | None, bool]:
        if not has_booking or booking is None:
            return None, False
        bag_tag = booking["baggage_tag"]
        t_bag = _emit_tool_start(toolbox, "get_baggage_status")
        try:
            with toolbox.scoped_thread_session() as tb:
                res = tb.get_baggage_status(bag_tag)
            _emit_tool_done(
                toolbox,
                "get_baggage_status",
                t_bag,
                detail=f"{res['current_stage']} at {res['current_location']}",
            )
            return res, True
        except BaggageStoreUnavailableError as exc:
            logger.warning("Baggage store unavailable for tag %s: %s", bag_tag, exc)
            _emit_tool_done(
                toolbox,
                "get_baggage_status",
                t_bag,
                status="warning",
                detail="Baggage tracking is temporarily unavailable",
            )
            return {
                "baggage_tag": bag_tag,
                "current_stage": "UNAVAILABLE",
                "current_location": "Baggage tracking is temporarily unavailable",
                "transfer_status": "UNKNOWN",
                "warning": "Baggage tracking is temporarily unavailable.",
            }, False

    def _fetch_baggage_policy() -> dict[str, Any] | None:
        if not needs_policy:
            return None
        t_pol = _emit_tool_start(toolbox, "search_airline_policies")
        with toolbox.scoped_thread_session() as tb:
            res = tb.search_airline_policies(
                query=query,
                booked_airline_code=booked_code,
                intent="AIRLINE_POLICY_QUERY",
            )
        _emit_tool_done(
            toolbox,
            "search_airline_policies",
            t_pol,
            detail=f"{len(res.get('airline_chunks', []))} airline + {len(res.get('regulatory_chunks', []))} regulatory excerpts",
        )
        return res

    with ThreadPoolExecutor(max_workers=2) as pool:
        bag_fut = pool.submit(_fetch_baggage)
        pol_fut = pool.submit(_fetch_baggage_policy)
        baggage, bag_ok = bag_fut.result()
        rag_res = pol_fut.result()

    if baggage and not bag_ok:
        warnings.append("Baggage tracking is temporarily unavailable.")
    if booking and baggage is not None:
        traces.append(
            _make_trace(
                "get_baggage_status",
                {"baggage_tag": booking["baggage_tag"]},
                f"Stage={baggage['current_stage']}" if bag_ok else "Baggage tracking temporarily unavailable",
                ok=bag_ok,
            )
        )

    out: dict[str, Any] = {
        "flight_status": booking.get("active_flight") if booking else None,
        "baggage_status": baggage,
        "partial_warnings": warnings,
        "knowledge_scope": "BOOKING_OPERATIONS",
        "tool_traces": traces,
        "workflow_nodes": [*_record_node(state, "baggage_only")],
    }
    if rag_res is not None:
        sources = rag_res.get("policy_sources", [])
        out.update(
            {
                "policy_chunks": rag_res.get("airline_chunks", []),
                "regulatory_chunks": rag_res.get("regulatory_chunks", []),
                "policy_sources": sources,
                "policy_verified": bool(rag_res.get("policy_verified")),
                "knowledge_scope": rag_res.get("knowledge_scope", "AIRLINE_POLICY"),
            }
        )
        traces.append(
            _make_trace(
                "search_airline_policies",
                {"booked_airline": booked_code or "NONE", "scope": out["knowledge_scope"]},
                f"airline_chunks={len(out['policy_chunks'])}, regulatory_chunks={len(out['regulatory_chunks'])}, verified={out['policy_verified']}",
            )
        )
        toolbox.emit(
            "policy_result",
            {
                "knowledge_scope": out["knowledge_scope"],
                "policy_verified": out["policy_verified"],
                "policy_sources": sources,
            },
        )

    _emit_node_done(
        toolbox,
        "baggage_only",
        t0,
        status="completed" if (bag_ok or rag_res is not None) else "warning",
    )
    return out


def policy_and_context_parallel_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    """Selective execution for AIRLINE_POLICY_QUERY / VOUCHER_AND_ASSISTANCE_QUERY (no OAG/alternatives/baggage)."""
    t0 = _emit_node_start(toolbox, "policy_and_context_parallel")
    booking = state.get("passenger_context")
    booked_code = booking.get("airline_code") if booking else None
    query = state.get("user_message") or ""
    intent = state.get("intent") or "AIRLINE_POLICY_QUERY"
    intents = set(state.get("intents") or [])
    check_vouchers = "VOUCHER_AND_ASSISTANCE_QUERY" in intents

    def _get_policy() -> dict[str, Any]:
        t = _emit_tool_start(toolbox, "search_airline_policies")
        with toolbox.scoped_thread_session() as tb:
            res = tb.search_airline_policies(
                query=query,
                booked_airline_code=booked_code,
                intent=intent,
            )
            if res.get("knowledge_scope") != "GENERAL_TRAVEL":
                try:
                    tb.record_rag_audit(
                        airline_id=booking.get("airline_id") if booking else None,
                        pnr=booking.get("pnr") if booking else None,
                        knowledge_scope=res.get("knowledge_scope", "AIRLINE_POLICY"),
                        policy_sources=res.get("policy_sources", []),
                    )
                except Exception as exc:
                    logger.debug("Skipping RAG audit log (%s)", exc)
        _emit_tool_done(
            toolbox,
            "search_airline_policies",
            t,
            detail=f"{len(res.get('airline_chunks', []))} airline + {len(res.get('regulatory_chunks', []))} regulatory excerpts",
        )
        return res

    def _get_flight() -> dict[str, Any] | None:
        requested_fn = _extract_mentioned_flight_number(query)
        fn = requested_fn or (booking["active_flight"]["flight_number"] if booking else None)
        if not fn:
            return None
        t = _emit_tool_start(toolbox, "get_flight_status")
        try:
            with toolbox.scoped_thread_session() as tb:
                res = tb.get_flight_status(fn)
            _emit_tool_done(toolbox, "get_flight_status", t, detail=f"{fn} {res['status']}")
            return res
        except ValueError:
            if booking:
                fallback_fn = booking["active_flight"]["flight_number"]
                with toolbox.scoped_thread_session() as tb:
                    res = tb.get_flight_status(fallback_fn)
                _emit_tool_done(toolbox, "get_flight_status", t, detail=f"{fallback_fn} {res['status']}")
                return res
            _emit_tool_done(toolbox, "get_flight_status", t, status="warning", detail=f"Flight {fn} not found")
            return None

    def _get_vouchers() -> dict[str, Any] | None:
        if not booking or not check_vouchers:
            return None
        t = _emit_tool_start(toolbox, "check_voucher_eligibility")
        with toolbox.scoped_thread_session() as tb:
            res = tb.check_voucher_eligibility(booking["id"])
        _emit_tool_done(
            toolbox,
            "check_voucher_eligibility",
            t,
            detail=f"Eligible={res.get('eligible')}",
        )
        return res

    with ThreadPoolExecutor(max_workers=3) as pool:
        pol_fut = pool.submit(_get_policy)
        flt_fut = pool.submit(_get_flight)
        vch_fut = pool.submit(_get_vouchers)
        rag_res = pol_fut.result()
        flight = flt_fut.result()
        voucher_elig = vch_fut.result()

    sources = rag_res.get("policy_sources", [])
    scope = rag_res.get("knowledge_scope", "AIRLINE_POLICY")
    assessment = _assess_disruption(flight)
    traces = list(state.get("tool_traces", []))
    if flight:
        traces.append(
            _make_trace(
                "get_flight_status",
                {"flight_number": flight["flight_number"]},
                f"{flight['flight_number']} status={flight['status']}, delay={flight['delay_minutes']}m",
            )
        )
    if voucher_elig:
        traces.append(
            _make_trace(
                "check_voucher_eligibility",
                {"booking_id": booking["id"]},
                f"Eligible={voucher_elig['eligible']} types={voucher_elig['eligible_types']}",
            )
        )
    if scope != "GENERAL_TRAVEL":
        traces.append(
            _make_trace(
                "search_airline_policies",
                {"booked_airline": booked_code or "NONE", "scope": scope},
                (
                    f"scope={scope}, airline_chunks={len(rag_res.get('airline_chunks', []))}, "
                    f"regulatory_chunks={len(rag_res.get('regulatory_chunks', []))}, verified={rag_res.get('policy_verified')}"
                ),
            )
        )

    toolbox.emit(
        "policy_result",
        {
            "knowledge_scope": scope,
            "policy_verified": bool(rag_res.get("policy_verified")),
            "policy_sources": sources,
        },
    )
    _emit_node_done(
        toolbox,
        "policy_and_context_parallel",
        t0,
        detail=f"{len(sources)} policy citation(s)",
    )
    return {
        "flight_status": flight,
        "disruption_assessment": assessment,
        "voucher_eligibility": voucher_elig,
        "knowledge_scope": scope,
        "policy_verified": bool(rag_res.get("policy_verified")),
        "policy_chunks": rag_res.get("airline_chunks", []),
        "regulatory_chunks": rag_res.get("regulatory_chunks", []),
        "policy_sources": sources,
        "policy_retrieval_error": rag_res.get("retrieval_error"),
        "tool_traces": traces,
        "workflow_nodes": [
            *_record_node(state, "policy_retrieval"),
            *(["voucher_eligibility_check"] if voucher_elig else []),
        ],
    }


def connection_risk_only_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    """Check connection risk; escalates to full recovery only when risk is HIGH or CRITICAL."""
    t0 = _emit_node_start(toolbox, "connection_risk_only")
    booking = state.get("passenger_context")
    booking_id = state.get("booking_id")
    if not booking or not booking_id:
        _emit_node_done(toolbox, "connection_risk_only", t0, detail="No active booking")
        return {
            "connection_risk": None,
            "workflow_nodes": _record_node(state, "connection_risk_only"),
        }

    fn = booking["active_flight"]["flight_number"]
    t_flt = _emit_tool_start(toolbox, "get_flight_status")
    flight = toolbox.get_flight_status(fn)
    _emit_tool_done(toolbox, "get_flight_status", t_flt, detail=f"{fn} {flight['status']}")

    t_conn = _emit_tool_start(toolbox, "calculate_connection_risk")
    conn = toolbox.calculate_connection_risk(booking_id)
    _emit_tool_done(
        toolbox,
        "calculate_connection_risk",
        t_conn,
        detail=f"{conn['risk_level']} ({conn['layover_minutes']}m)" if conn else "Direct flight",
    )

    traces = [
        *state.get("tool_traces", []),
        _make_trace("get_flight_status", {"flight_number": fn}, f"{fn} status={flight['status']}"),
    ]
    if conn:
        traces.append(
            _make_trace(
                "calculate_connection_risk",
                {"booking_id": booking_id},
                f"Risk={conn['risk_level']} ({conn['layover_minutes']}m layover)",
            )
        )

    _emit_node_done(toolbox, "connection_risk_only", t0)
    return {
        "flight_status": flight,
        "disruption_assessment": _assess_disruption(flight),
        "connection_risk": conn,
        "knowledge_scope": "BOOKING_OPERATIONS",
        "tool_traces": traces,
        "workflow_nodes": _record_node(state, "connection_risk_analysis"),
    }


def flight_status_node(state: RecoveryAgentState, toolbox: AgentBackendToolbox) -> dict[str, Any]:
    t0 = _emit_node_start(toolbox, "flight_status_retrieval")
    if not state.get("has_active_booking"):
        _emit_node_done(toolbox, "flight_status_retrieval", t0, detail="No booking")
        return {
            "flight_status": None,
            "airport_info": None,
            "workflow_nodes": _record_node(state, "flight_status_retrieval"),
        }

    booking = state["passenger_context"]
    assert booking is not None
    fn = booking["active_flight"]["flight_number"]
    origin_code = booking["active_flight"]["origin_code"]

    flight, origin_info = _fetch_flight_and_airport(toolbox, fn, origin_code, include_airport=True)
    toolbox.emit("flight_result", {"flight_status": flight, "airport_info": origin_info})

    traces = [
        *state.get("tool_traces", []),
        _make_trace(
            "get_flight_status",
            {"flight_number": fn},
            f"{fn} status={flight['status']}, delay={flight['delay_minutes']}m, gate={flight['gate']}",
        ),
        _make_trace(
            "get_airport_information",
            {"airport_code": origin_code},
            f"{origin_code} transfer desk: {origin_info['transfer_desk_location'] if origin_info else 'N/A'}",
        ),
    ]
    _emit_node_done(toolbox, "flight_status_retrieval", t0, detail=f"{fn} is {flight['status']}")
    return {
        "flight_status": flight,
        "airport_info": origin_info,
        "tool_traces": traces,
        "workflow_nodes": _record_node(state, "flight_status_retrieval"),
    }


def disruption_assessment_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox | None = None
) -> dict[str, Any]:
    t0 = _emit_node_start(toolbox, "disruption_assessment") if toolbox else time.perf_counter()
    assessment = _assess_disruption(state.get("flight_status"))
    if toolbox:
        _emit_node_done(
            toolbox,
            "disruption_assessment",
            t0,
            detail=assessment["severity"] if assessment else "No active flight",
        )
    return {
        "disruption_assessment": assessment,
        "workflow_nodes": _record_node(state, "disruption_assessment"),
    }


def recovery_parallel_research_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    """Selective parallel fan-out for recovery / rebooking / alternative flight queries."""
    t0 = _emit_node_start(toolbox, "recovery_parallel_research")
    booking = state.get("passenger_context")
    booking_id = state.get("booking_id")
    query = state.get("user_message") or ""
    intent = state.get("intent") or "DELAY_RECOVERY"
    intents = set(state.get("intents") or [])
    assessment = state.get("disruption_assessment") or {}
    warnings = list(state.get("partial_warnings", []))

    if not booking or not booking_id:
        rag_res = toolbox.search_airline_policies(
            query=query,
            booked_airline_code=None,
            intent=intent,
        )
        _emit_node_done(toolbox, "recovery_parallel_research", t0, detail="Policy search only")
        return {
            "alternative_flights": [],
            "near_flights": [],
            "near_route": None,
            "oag_master_data": None,
            "voucher_eligibility": None,
            "baggage_status": None,
            "knowledge_scope": rag_res.get("knowledge_scope", "AIRLINE_POLICY"),
            "policy_verified": bool(rag_res.get("policy_verified")),
            "policy_chunks": rag_res.get("airline_chunks", []),
            "regulatory_chunks": rag_res.get("regulatory_chunks", []),
            "policy_sources": rag_res.get("policy_sources", []),
            "policy_retrieval_error": rag_res.get("retrieval_error"),
            "workflow_nodes": _record_node(state, "recovery_option_search"),
        }

    booking_orig = booking["active_flight"]["origin_code"]
    booking_dest = booking["active_flight"]["destination_code"]
    booked_code = booking.get("airline_code")
    bag_tag = booking["baggage_tag"]
    delay_mins = int(assessment.get("delay_minutes") or 0)
    is_disrupted = assessment.get("status") in {"DELAYED", "CANCELLED"} or delay_mins >= 60

    route_match = re.search(r"\b([A-Z]{3})\s*(?:TO|->|-)\s*([A-Z]{3})\b", query.upper())
    near_orig = route_match.group(1) if route_match else booking_orig
    near_dest = route_match.group(2) if route_match else booking_dest
    near_route = f"{near_orig}->{near_dest}"
    custom_route_requested = (near_orig != booking_orig) or (near_dest != booking_dest)

    # Selective checks based on detected intents and disruption state
    need_policy = bool(
        intents & {"DELAY_RECOVERY", "CANCELLATION_RECOVERY", "AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}
    ) or is_disrupted
    need_vouchers = bool(
        intents & {"DELAY_RECOVERY", "CANCELLATION_RECOVERY", "VOUCHER_AND_ASSISTANCE_QUERY"}
    ) or is_disrupted
    need_baggage = (
        "BAGGAGE_STATUS_QUERY" in intents
        or "CONNECTION_RISK_QUERY" in intents
        or assessment.get("status") == "CANCELLED"
        or delay_mins >= 180
    )

    def _task_alternatives() -> list[dict[str, Any]]:
        t = _emit_tool_start(toolbox, "search_alternative_flights")
        with toolbox.scoped_thread_session() as tb:
            res = tb.search_alternative_flights(booking_id)
        _emit_tool_done(
            toolbox,
            "search_alternative_flights",
            t,
            detail=f"{len(res)} alternative(s)" + (f" (top: {res[0]['flight_number']})" if res else ""),
        )
        return res

    def _task_near_flights() -> list[dict[str, Any]]:
        t = _emit_tool_start(toolbox, "search_near_flights")
        with toolbox.scoped_thread_session() as tb:
            res = tb.search_near_flights(near_orig, near_dest)
        _emit_tool_done(toolbox, "search_near_flights", t, detail=f"{len(res)} live schedules ({near_route})")
        return res

    def _task_policy() -> dict[str, Any]:
        t = _emit_tool_start(toolbox, "search_airline_policies")
        with toolbox.scoped_thread_session() as tb:
            res = tb.search_airline_policies(
                query=query,
                booked_airline_code=booked_code,
                intent=intent,
            )
            if res.get("knowledge_scope") != "GENERAL_TRAVEL":
                try:
                    tb.record_rag_audit(
                        airline_id=booking.get("airline_id"),
                        pnr=booking.get("pnr"),
                        knowledge_scope=res.get("knowledge_scope", "AIRLINE_POLICY"),
                        policy_sources=res.get("policy_sources", []),
                    )
                except Exception as exc:
                    logger.debug("Skipping RAG audit log (%s)", exc)
        _emit_tool_done(
            toolbox,
            "search_airline_policies",
            t,
            detail=f"{len(res.get('airline_chunks', []))} airline + {len(res.get('regulatory_chunks', []))} regulatory excerpts",
        )
        return res

    def _task_vouchers() -> dict[str, Any]:
        t = _emit_tool_start(toolbox, "check_voucher_eligibility")
        with toolbox.scoped_thread_session() as tb:
            res = tb.check_voucher_eligibility(booking_id)
        _emit_tool_done(
            toolbox,
            "check_voucher_eligibility",
            t,
            detail=f"Eligible={res.get('eligible')} types={res.get('eligible_types')}",
        )
        return res

    def _task_baggage() -> tuple[dict[str, Any], bool]:
        t = _emit_tool_start(toolbox, "get_baggage_status")
        try:
            with toolbox.scoped_thread_session() as tb:
                res = tb.get_baggage_status(bag_tag)
            _emit_tool_done(
                toolbox,
                "get_baggage_status",
                t,
                detail=f"{res['current_stage']} at {res['current_location']}",
            )
            return res, True
        except BaggageStoreUnavailableError as exc:
            logger.warning("MongoDB baggage store unavailable for tag %s: %s", bag_tag, exc)
            _emit_tool_done(
                toolbox,
                "get_baggage_status",
                t,
                status="warning",
                detail="Baggage tracking is temporarily unavailable",
            )
            return {
                "baggage_tag": bag_tag,
                "current_stage": "UNAVAILABLE",
                "current_location": "Baggage tracking is temporarily unavailable",
                "transfer_status": "UNKNOWN",
                "warning": "Baggage tracking is temporarily unavailable.",
            }, False

    with ThreadPoolExecutor(max_workers=5) as pool:
        f_alts = pool.submit(_task_alternatives)
        f_policy = pool.submit(_task_policy) if need_policy else None
        f_vouch = pool.submit(_task_vouchers) if need_vouchers else None
        f_bag = pool.submit(_task_baggage) if need_baggage else None
        f_near = pool.submit(_task_near_flights) if custom_route_requested else None

        alternatives = f_alts.result()
        rag_res = f_policy.result() if f_policy is not None else {}
        voucher_elig = f_vouch.result() if f_vouch is not None else None
        if f_bag is not None:
            baggage, bag_ok = f_bag.result()
        else:
            baggage, bag_ok = None, True

        if f_near is not None:
            near_flights = f_near.result()
        else:
            near_flights = [a for a in alternatives if a.get("is_live_external")]

    if need_baggage and not bag_ok:
        warnings.append("Baggage tracking is temporarily unavailable.")

    traces = list(state.get("tool_traces", []))
    traces.append(
        _make_trace(
            "search_alternative_flights",
            {"booking_id": booking_id},
            f"Found {len(alternatives)} alternative flight(s)"
            + (f" (top: {alternatives[0]['flight_number']})" if alternatives else ""),
        )
    )
    if voucher_elig is not None:
        traces.append(
            _make_trace(
                "check_voucher_eligibility",
                {"booking_id": booking_id},
                f"Eligible={voucher_elig['eligible']} types={voucher_elig['eligible_types']}",
            )
        )
    if baggage is not None:
        traces.append(
            _make_trace(
                "get_baggage_status",
                {"baggage_tag": bag_tag},
                f"Stage={baggage['current_stage']} at {baggage['current_location']}"
                if bag_ok
                else "Baggage tracking temporarily unavailable",
                ok=bag_ok,
            )
        )
    if near_flights or custom_route_requested:
        traces.append(
            _make_trace(
                "search_near_flights",
                {"origin": near_orig, "destination": near_dest},
                f"Found {len(near_flights)} OAG live schedule(s) on {near_route}",
            )
        )

    sources = rag_res.get("policy_sources", [])
    scope = rag_res.get("knowledge_scope", "BOOKING_OPERATIONS")
    if rag_res and scope != "GENERAL_TRAVEL":
        traces.append(
            _make_trace(
                "search_airline_policies",
                {"booked_airline": booked_code or "NONE", "scope": scope},
                (
                    f"scope={scope}, airline_chunks={len(rag_res.get('airline_chunks', []))}, "
                    f"regulatory_chunks={len(rag_res.get('regulatory_chunks', []))}, verified={rag_res.get('policy_verified')}"
                ),
            )
        )
        toolbox.emit(
            "policy_result",
            {
                "knowledge_scope": scope,
                "policy_verified": bool(rag_res.get("policy_verified")),
                "policy_sources": sources,
            },
        )

    _emit_node_done(
        toolbox,
        "recovery_parallel_research",
        t0,
        status="completed" if bag_ok else "warning",
        detail=f"{len(alternatives)} alternative(s)",
    )

    return {
        "alternative_flights": alternatives,
        "near_flights": near_flights,
        "near_route": near_route,
        "oag_master_data": None,
        "voucher_eligibility": voucher_elig,
        "baggage_status": baggage,
        "partial_warnings": warnings,
        "knowledge_scope": scope,
        "policy_verified": bool(rag_res.get("policy_verified")),
        "policy_chunks": rag_res.get("airline_chunks", []),
        "regulatory_chunks": rag_res.get("regulatory_chunks", []),
        "policy_sources": sources,
        "policy_retrieval_error": rag_res.get("retrieval_error"),
        "tool_traces": traces,
        "workflow_nodes": [
            *_record_node(state, "recovery_option_search"),
            *(["voucher_and_baggage_evaluation"] if (voucher_elig or baggage) else []),
            *(["policy_retrieval"] if rag_res else []),
        ],
    }


def seats_and_connection_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    """Dependent step: check open seats on top candidate flights & connection risk in parallel."""
    t0 = _emit_node_start(toolbox, "seats_and_connection_analysis")
    alternatives = state.get("alternative_flights") or []
    booking_id = state.get("booking_id")
    if not booking_id and not alternatives:
        _emit_node_done(toolbox, "seats_and_connection_analysis", t0, detail="No candidates")
        return {"workflow_nodes": _record_node(state, "connection_risk_analysis")}

    top_candidates = [a for a in alternatives[:3] if not a.get("is_live_external")]
    seat_details: dict[str, int] = {}
    traces = list(state.get("tool_traces", []))

    def _check_seats(flight_num: str) -> tuple[str, list[dict[str, Any]]]:
        t = _emit_tool_start(toolbox, "get_available_seats")
        with toolbox.scoped_thread_session() as tb:
            res = tb.get_available_seats(flight_num)
        _emit_tool_done(
            toolbox,
            "get_available_seats",
            t,
            detail=f"{len(res)} open seat(s) on {flight_num}",
        )
        return flight_num, res

    def _check_conn() -> dict[str, Any] | None:
        if not booking_id:
            return None
        t = _emit_tool_start(toolbox, "calculate_connection_risk")
        with toolbox.scoped_thread_session() as tb:
            res = tb.calculate_connection_risk(booking_id)
        if res:
            _emit_tool_done(
                toolbox,
                "calculate_connection_risk",
                t,
                detail=f"{res['risk_level']} ({res['layover_minutes']}m)",
            )
        else:
            _emit_tool_done(toolbox, "calculate_connection_risk", t, detail="Direct flight")
        return res

    with ThreadPoolExecutor(max_workers=4) as pool:
        seat_futures = [pool.submit(_check_seats, a["flight_number"]) for a in top_candidates]
        conn_future = pool.submit(_check_conn)

        for fut in as_completed(seat_futures):
            fn, seats = fut.result()
            seat_details[fn] = len(seats)
            traces.append(
                _make_trace(
                    "get_available_seats",
                    {"flight_number": fn},
                    f"{len(seats)} seat(s) open on {fn}",
                )
            )

        conn_risk = conn_future.result()
        if conn_risk:
            traces.append(
                _make_trace(
                    "calculate_connection_risk",
                    {"booking_id": booking_id},
                    f"Risk={conn_risk['risk_level']} ({conn_risk['layover_minutes']}m layover)",
                )
            )

    _emit_node_done(toolbox, "seats_and_connection_analysis", t0)
    return {
        "seat_details": seat_details,
        "connection_risk": conn_risk,
        "tool_traces": traces,
        "workflow_nodes": _record_node(state, "connection_risk_analysis"),
    }


def _build_structured_recovery(
    state: RecoveryAgentState,
    pending_action: dict[str, Any] | None,
) -> dict[str, Any] | None:
    intents = set(state.get("intents") or [])
    if "GENERAL_TRAVEL_QUESTION" in intents:
        return None

    booking = state.get("passenger_context")
    flight = state.get("flight_status")
    assessment = state.get("disruption_assessment")
    alts = state.get("alternative_flights") or []
    seat_details = state.get("seat_details") or {}
    elig = state.get("voucher_eligibility") or {}
    bag = state.get("baggage_status")
    conn = state.get("connection_risk")
    sources = state.get("policy_sources") or []
    warnings = list(state.get("partial_warnings") or [])

    booking_ctx = (
        {
            "booking_id": booking["id"],
            "pnr": booking["pnr"],
            "airline_code": booking["airline_code"],
            "airline_name": booking["airline_name"],
            "passenger_name": booking["passenger_name"],
            "seat_number": booking["seat_number"],
            "booking_status": booking["booking_status"],
            "baggage_tag": booking.get("baggage_tag"),
        }
        if booking
        else None
    )

    has_recovery = bool(intents & RECOVERY_INTENTS) or (
        "CONNECTION_RISK_QUERY" in intents and bool(alts)
    )
    is_baggage_only = "BAGGAGE_STATUS_QUERY" in intents and not has_recovery
    is_policy = bool(intents & {"AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}) and not has_recovery
    is_status = ("FLIGHT_STATUS_QUERY" in intents or "PASSENGER_BOOKING_QUERY" in intents) and not has_recovery and not is_policy and not is_baggage_only

    if has_recovery:
        display_mode = "recovery"
    elif is_baggage_only:
        display_mode = "baggage"
    elif is_policy:
        display_mode = "policy"
    elif is_status:
        display_mode = "flight_status" if "FLIGHT_STATUS_QUERY" in intents else "booking"
    else:
        display_mode = "none"

    rec_fn = (pending_action or {}).get("target_flight_number") or (
        alts[0]["flight_number"] if (has_recovery and alts) else None
    )

    alt_cards: list[dict[str, Any]] = []
    if has_recovery:
        seen_flight_nums: set[str] = set()
        ordered_alts = sorted(
            alts,
            key=lambda x: 1 if (x.get("is_live_external") or x.get("data_source") == "OAG_LIVE") else 0,
        )
        for a in ordered_alts:
            fn = a["flight_number"]
            if fn in seen_flight_nums:
                continue
            seen_flight_nums.add(fn)
            idx = len(alt_cards)
            if idx >= 5:
                break
            is_oag = bool(a.get("is_live_external")) or a.get("data_source") == "OAG_LIVE"
            open_seats = seat_details.get(fn, a.get("available_seats"))
            tier = (
                "Fastest Recovery"
                if idx == 0
                else ("Balanced Option" if idx == 1 else "Flexible Alternative")
            )
            alt_cards.append(
                {
                    "flight_id": a.get("id") if not is_oag else None,
                    "airline_code": a.get("airline_code"),
                    "airline_name": a.get("airline_name") or a.get("airline_code") or "Airline",
                    "flight_number": fn,
                    "origin": a.get("origin_code") or (flight["origin_code"] if flight else ""),
                    "destination": a.get("destination_code") or (flight["destination_code"] if flight else ""),
                    "scheduled_departure": a.get("estimated_departure") or a.get("scheduled_departure"),
                    "scheduled_arrival": a.get("estimated_arrival") or a.get("scheduled_arrival"),
                    "duration_minutes": a.get("duration_minutes"),
                    "stops": int(a.get("stops") or 0),
                    "available_seats": None if is_oag else open_seats,
                    "connection_risk": (conn or {}).get("risk_level", "LOW"),
                    "recommendation_tier": tier,
                    "is_bookable": not is_oag and (open_seats is None or open_seats > 0),
                    "is_recommended": fn == rec_fn or idx == 0,
                    "source": "oag_live" if is_oag else "airline_inventory",
                    "notes": a.get("recommendation_reason"),
                }
            )

    assist_cards: list[dict[str, Any]] = []
    if (has_recovery or is_policy) and elig:
        eligible_types = set(elig.get("eligible_types") or [])
        existing_vouchers = {v["voucher_type"]: v for v in (booking.get("vouchers") or [])} if booking else {}
        for vtype, title, amt in [
            ("MEAL", "Meal Refreshment Voucher", 18.0),
            ("HOTEL", "Overnight Hotel Accommodation", 120.0),
            ("LOUNGE", "Airport Lounge Access", 35.0),
        ]:
            issued = existing_vouchers.get(vtype)
            if vtype in eligible_types or issued:
                assist_cards.append(
                    {
                        "voucher_type": vtype,
                        "title": title,
                        "eligibility_status": "CONFIRMED",
                        "amount_usd": issued.get("amount") if issued else amt,
                        "condition": elig.get("reason"),
                        "source_citation": "Verified Backend Entitlement",
                        "issued_voucher_code": issued.get("voucher_code") if issued else None,
                    }
                )

    if has_recovery or is_policy:
        for src in sources[:2]:
            if src.get("scope") == "AIRLINE":
                assist_cards.append(
                    {
                        "voucher_type": "REBOOKING",
                        "title": f"{src.get('airline_code') or 'Airline'} Policy Guidance",
                        "eligibility_status": "POLICY_RULE",
                        "amount_usd": None,
                        "condition": src.get("section_heading") or "Check applicable fare & disruption clause",
                        "source_citation": f"{src.get('document_name')} v{src.get('version')} (p.{src.get('page_range')})",
                        "issued_voucher_code": None,
                    }
                )
                break

    bag_card = None
    if bag and (has_recovery or is_baggage_only):
        bag_avail = bag.get("current_stage") != "UNAVAILABLE"
        bag_card = {
            "baggage_tag": bag.get("baggage_tag"),
            "status": bag.get("current_stage"),
            "current_location": bag.get("current_location"),
            "last_scan_at": bag.get("last_updated_at"),
            "available": bag_avail,
            "warning_message": bag.get("warning") if not bag_avail else None,
        }

    return {
        "display_mode": display_mode,
        "booking_context": booking_ctx,
        "flight_status": flight if display_mode in {"flight_status", "booking", "recovery"} else None,
        "disruption_summary": assessment if display_mode in {"flight_status", "recovery"} else None,
        "alternative_flights": alt_cards,
        "assistance_options": assist_cards,
        "baggage_summary": bag_card,
        "policy_citations": sources if (display_mode in {"policy", "recovery"} or (display_mode == "baggage" and sources)) else [],
        "partial_warnings": warnings,
        "recommended_flight_number": rec_fn,
    }


def _build_general_travel_fallback(user_msg: str) -> str:
    low = user_msg.lower()
    if "japan" in low:
        return (
            "The best times to visit Japan are **spring (late March to May)** for cherry blossoms and mild weather, "
            "and **autumn (mid-September to November)** for vibrant foliage and comfortable sightseeing temperatures."
        )
    if "pack" in low:
        return (
            "For a long-haul flight, pack essentials in your carry-on: travel documents, medications, a portable power bank, "
            "a light layer or jacket, noise-cancelling headphones, and one spare change of clothes."
        )
    if "direct" in low and "connecting" in low:
        return (
            "A **direct (nonstop) flight** flies straight from origin to destination without stopping, minimizing delay and baggage-transfer risks. "
            "A **connecting flight** stops at an intermediate hub where passengers and checked baggage transfer to another aircraft."
        )
    return (
        "I can assist with general travel tips as well as live flight status, airline policies, baggage tracking, "
        "and recovery options for your Air sync AI bookings."
    )


def _build_deterministic_reply(
    ctx: dict[str, Any],
    intents: set[str],
    fallback_reason: str | None,
) -> str:
    scope = ctx.get("knowledge_scope", "BOOKING_OPERATIONS")
    if scope == "GENERAL_TRAVEL" or "GENERAL_TRAVEL_QUESTION" in intents:
        return _build_general_travel_fallback(ctx.get("user_message", ""))

    lines: list[str] = []
    has_booking = bool(ctx.get("has_active_booking"))
    cf = ctx.get("current_flight")

    if "FLIGHT_STATUS_QUERY" in intents and not (intents & RECOVERY_INTENTS):
        if has_booking and cf:
            lines.append(f"### Live Flight Status — {cf['flight_number']} ({cf['route']})")
            lines.append(
                f"Your booked flight **{cf['flight_number']}** ({ctx['airline_name']}, PNR `{ctx['pnr']}`) "
                f"is currently **{cf['status']}**"
                + (f" by **{cf['delay_minutes']} minutes**." if cf["delay_minutes"] else " (no active delay).")
            )
            lines.append(f"- **Terminal / Gate:** Terminal {cf['terminal']}, Gate {cf['gate']}")
            if cf.get("scheduled_departure") and cf.get("estimated_departure"):
                lines.append(
                    f"- **Departure:** Scheduled `{cf['scheduled_departure']}` / Updated `{cf['estimated_departure']}`"
                )
            if cf["status"] in {"DELAYED", "CANCELLED"}:
                lines.append("")
                lines.append(
                    "If you would like to explore alternative flights or check eligible assistance under your airline policy, "
                    "ask me to find recovery options."
                )
        else:
            lines.append("### Flight Status\nNo active booking was found on your account.")
        return "\n".join(lines)

    if "BAGGAGE_STATUS_QUERY" in intents and not (intents & RECOVERY_INTENTS):
        bag = ctx.get("baggage") or {}
        if has_booking and bag:
            lines.append(f"### Baggage Tracking — Tag `{bag.get('tag')}`")
            if bag.get("stage") == "UNAVAILABLE":
                lines.append("Live baggage tracking is temporarily unavailable. Your booking details remain verified.")
            else:
                lines.append(
                    f"Your bag (`{bag.get('tag')}`) is currently **{bag.get('stage')}** at **{bag.get('location')}** "
                    f"(Transfer status: {bag.get('transfer_status')})."
                )
        else:
            lines.append("### Baggage Tracking\nNo checked baggage record was found for an active booking.")
        return "\n".join(lines)

    if has_booking and cf:
        lines.append(
            f"Your flight **{cf['flight_number']}** ({cf['route']} • **{ctx['airline_name']}**, PNR `{ctx['pnr']}`) "
            f"is currently **{cf['status']}**"
            + (f" with a **{cf['delay_minutes']}-minute delay**." if cf["delay_minutes"] else ".")
        )

    policy_chunks = ctx.get("policy_chunks") or []
    reg_chunks = ctx.get("regulatory_chunks") or []
    if scope in {"AIRLINE_POLICY", "CROSS_AIRLINE_COMPARISON"} or policy_chunks:
        if policy_chunks:
            label = (
                "Cross-Airline Policy Comparison"
                if scope == "CROSS_AIRLINE_COMPARISON"
                else f"{ctx.get('airline_name') or 'Airline'} Policy Details"
            )
            lines.append("")
            lines.append(f"### {label}")
            for ch in policy_chunks[:4]:
                excerpt = (ch.get("excerpt") or ch.get("chunk_text") or "").replace("\n", " ")[:240]
                lines.append(
                    f"- **[{ch['airline_code']} • {ch['document_name']} v{ch['version']}, p.{ch['page_range']}]** "
                    f"*{ch['section_heading']}*: {excerpt}..."
                )
        elif scope in {"AIRLINE_POLICY", "CROSS_AIRLINE_COMPARISON"}:
            target = ctx.get("airline_name") or "your airline"
            lines.append("")
            lines.append(
                f"- **Policy Verification:** I could not verify an official uploaded policy PDF for **{target}**."
            )

        if reg_chunks:
            lines.append("")
            lines.append("### Shared Regulatory Baseline (DGCA Passenger Rights)")
            for ch in reg_chunks[:2]:
                excerpt = (ch.get("excerpt") or ch.get("chunk_text") or "").replace("\n", " ")[:220]
                lines.append(
                    f"- **[{ch['document_name']} p.{ch['page_range']}]** *{ch['section_heading']}*: {excerpt}..."
                )

    if has_booking:
        elig = ctx.get("voucher_eligibility") or {}
        conn = ctx.get("connection_risk")
        alts = ctx.get("top_alternatives") or []
        pending = ctx.get("pending_confirmation_action")

        if conn and conn["risk_level"] in {"HIGH", "CRITICAL", "MEDIUM"}:
            lines.append(f"- **Connection Alert:** {conn['summary']}")

        if elig:
            lines.append("")
            lines.append("### Passenger Assistance")
            lines.append(
                "- **Backend Eligibility:** "
                + (
                    f"Confirmed eligible for **{', '.join(elig['eligible_types'])}** ({elig['reason']})."
                    if elig.get("eligible")
                    else elig.get("reason", "No automatic voucher triggered at this time.")
                )
            )

        if alts and (intents & RECOVERY_INTENTS):
            best = alts[0]
            lines.append("")
            lines.append("### Available Recovery Options")
            lines.append(
                f"- **Recommended Option ({best['flight_number']}):** Suitability {best['suitability_score']}/100, "
                f"{best['available_seats']} seats available (example seat `{best['sample_seat']}`). {best['reason']}."
            )

        if pending:
            lines.append("")
            lines.append("### Recommended Next Step")
            lines.append(
                f"Please review the options below and confirm if you would like me to proceed with **{pending['summary']}**."
            )

    if fallback_reason:
        lines.append("")
        lines.append(f"_Grounded backend mode active ({fallback_reason})._")

    return "\n".join(lines)


def recommendation_and_approval_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    t0 = _emit_node_start(toolbox, "recommendation_and_approval")
    booking = state.get("passenger_context")
    flight = state.get("flight_status")
    assessment = state.get("disruption_assessment")
    alts = state.get("alternative_flights") or []
    elig = state.get("voucher_eligibility") or {}
    bag = state.get("baggage_status") or {}
    conn_risk = state.get("connection_risk")
    intent = state.get("intent", "PASSENGER_BOOKING_QUERY")
    intents = set(state.get("intents") or [intent])
    user_msg = state.get("user_message", "")
    knowledge_scope = (
        "GENERAL_TRAVEL"
        if intent == "GENERAL_TRAVEL_QUESTION"
        else state.get("knowledge_scope", "BOOKING_OPERATIONS")
    )

    pending_action: dict[str, Any] | None = None
    requires_confirmation = False

    has_recovery_intent = bool(intents & RECOVERY_INTENTS) or (
        "CONNECTION_RISK_QUERY" in intents and bool(alts)
    )
    explicit_voucher_claim = (
        "VOUCHER_AND_ASSISTANCE_QUERY" in intents
        and not ("AIRLINE_POLICY_QUERY" in intents and "if " in user_msg.lower())
        and any(w in user_msg.lower() for w in ("issue", "claim", "send me", "generate", "request voucher"))
    )

    if booking and flight and assessment and intent != "GENERAL_TRAVEL_QUESTION":
        requested_flight_match = re.search(r"\b([A-Z0-9]{2}\d{3,4})\b", user_msg.upper())
        chosen_alt = next((a for a in alts if not a.get("is_live_external")), None)
        if requested_flight_match and alts:
            code = requested_flight_match.group(1)
            for a in alts:
                if a["flight_number"] == code and not a.get("is_live_external"):
                    chosen_alt = a
                    break

        if has_recovery_intent and chosen_alt is not None and booking["booking_status"] != "REBOOKED":
            seat = (chosen_alt.get("available_seat_numbers") or ["14A"])[0]
            pending_action = {
                "action_type": "REBOOK_FLIGHT",
                "booking_id": booking["id"],
                "pnr": booking["pnr"],
                "target_flight_id": chosen_alt["id"],
                "target_flight_number": chosen_alt["flight_number"],
                "seat_number": seat,
                "summary": (
                    f"Rebook PNR {booking['pnr']} from {flight['flight_number']} to "
                    f"{chosen_alt['flight_number']} (Seat {seat}, {chosen_alt['suitability_score']}/100 match)"
                ),
            }
            requires_confirmation = True
        elif explicit_voucher_claim and elig.get("eligible") and elig.get("eligible_types"):
            vtype = (
                "HOTEL"
                if "hotel" in user_msg.lower() and "HOTEL" in elig["eligible_types"]
                else elig["eligible_types"][0]
            )
            pending_action = {
                "action_type": "ISSUE_VOUCHER",
                "booking_id": booking["id"],
                "pnr": booking["pnr"],
                "voucher_type": vtype,
                "summary": f"Issue {vtype} voucher for PNR {booking['pnr']} ({elig['reason']})",
            }
            requires_confirmation = True

    structured = _build_structured_recovery(state, pending_action)

    flight_summary_ctx = (
        {
            "flight_number": flight["flight_number"],
            "route": f"{flight['origin_code']}->{flight['destination_code']}",
            "status": flight["status"],
            "delay_minutes": flight["delay_minutes"],
            "scheduled_departure": flight.get("scheduled_departure"),
            "estimated_departure": flight.get("estimated_departure"),
            "scheduled_arrival": flight.get("scheduled_arrival"),
            "estimated_arrival": flight.get("estimated_arrival"),
            "gate": flight.get("gate"),
            "terminal": flight.get("terminal"),
            "disruption_reason": flight.get("disruption_reason"),
            "data_source": flight.get("data_source", "SYNTHETIC_DB"),
        }
        if flight and intent != "GENERAL_TRAVEL_QUESTION"
        else None
    )

    is_hypothetical = bool(state.get("is_hypothetical"))
    missing_items: list[str] = list(state.get("partial_warnings") or [])
    if ("AIRLINE_POLICY_QUERY" in intents or "VOUCHER_AND_ASSISTANCE_QUERY" in intents) and not state.get("policy_verified"):
        missing_items.append("Official airline policy documents did not return matching clauses for this query.")
    if "BAGGAGE_STATUS_QUERY" in intents and (not bag or bag.get("current_stage") == "UNAVAILABLE"):
        missing_items.append("Live baggage tracking scans are unavailable or no active baggage tag exists.")

    evidence_boundaries = {
        "query_mode": "HYPOTHETICAL_POLICY_CHECK" if is_hypothetical else "LIVE_OPERATIONS",
        "authoritative_live_flight": (
            f"{flight['flight_number']} is currently {flight['status']} ({flight.get('delay_minutes', 0)}m delay)"
            if flight
            else "No live flight record fetched"
        ),
        "policy_verification": (
            f"VERIFIED_ACTIVE_POLICY ({len(state.get('policy_chunks') or [])} airline, {len(state.get('regulatory_chunks') or [])} regulatory chunks)"
            if state.get("policy_verified")
            else "UNVERIFIED_OR_NOT_FETCHED"
        ),
        "missing_or_unavailable": missing_items,
    }

    grounded_context: dict[str, Any] = {
        "user_message": user_msg,
        "intents": sorted(intents),
        "knowledge_scope": knowledge_scope,
        "has_active_booking": bool(booking) and intent != "GENERAL_TRAVEL_QUESTION",
        "policy_verified": bool(state.get("policy_verified")),
        "evidence_boundaries": evidence_boundaries,
        "partial_warnings": state.get("partial_warnings", []),
        "conversation_history": state.get("conversation_history") or [],
        "current_flight": flight_summary_ctx,
        "policy_chunks": [
            {
                "airline_code": c["airline_code"],
                "document_name": c["document_name"],
                "version": c["version"],
                "page_range": c["page_range"],
                "section_heading": c["section_heading"],
                "excerpt": (c.get("chunk_text") or "")[:450],
            }
            for c in (state.get("policy_chunks") or [])[:4]
        ],
        "regulatory_chunks": [
            {
                "document_name": c["document_name"],
                "page_range": c["page_range"],
                "section_heading": c["section_heading"],
                "excerpt": (c.get("chunk_text") or "")[:350],
            }
            for c in (state.get("regulatory_chunks") or [])[:2]
        ],
        "booking_raw": booking,
    }

    if booking and flight and intent != "GENERAL_TRAVEL_QUESTION":
        grounded_context.update(
            {
                "passenger": booking["passenger_name"],
                "pnr": booking["pnr"],
                "airline_code": booking["airline_code"],
                "airline_name": booking["airline_name"],
                "current_flight": flight_summary_ctx,
                "disruption_assessment": assessment,
                "connection_risk": conn_risk,
                "top_alternatives": (
                    [
                        {
                            "flight_number": a["flight_number"],
                            "estimated_departure": a["estimated_departure"],
                            "estimated_arrival": a["estimated_arrival"],
                            "stops": a["stops"],
                            "available_seats": a["available_seats"],
                            "sample_seat": a["available_seat_numbers"][0]
                            if a.get("available_seat_numbers")
                            else None,
                            "suitability_score": a["suitability_score"],
                            "reason": a["recommendation_reason"],
                            "data_source": a.get("data_source", "SYNTHETIC_DB"),
                        }
                        for a in alts[:4]
                    ]
                    if has_recovery_intent
                    else []
                ),
                "voucher_eligibility": elig if (has_recovery_intent or "VOUCHER_AND_ASSISTANCE_QUERY" in intents) else None,
                "baggage": (
                    {
                        "tag": bag.get("baggage_tag"),
                        "stage": bag.get("current_stage"),
                        "location": bag.get("current_location"),
                        "transfer_status": bag.get("transfer_status"),
                    }
                    if bag and (has_recovery_intent or "BAGGAGE_STATUS_QUERY" in intents)
                    else None
                ),
                "pending_confirmation_action": pending_action,
            }
        )

    llm, cfg = llm_provider_manager.build_chat_model()
    mode = "llm"
    fallback_reason = cfg.configuration_issue
    reply = ""
    traces = list(state.get("tool_traces", []))

    prompt_payload = {k: v for k, v in grounded_context.items() if k != "booking_raw"}
    compact_prompt = build_compact_prompt(user_msg, prompt_payload)

    # Safe, strictly scoped response cache for context-independent & immediate repeat queries
    resp_cache_key: str | None = None
    resp_cache_ttl = 0
    if llm is not None and not requires_confirmation and not (intents & {"REBOOKING_REQUEST", "CONFIRM_ACTION", "DECLINE_ACTION"}):
        q_norm = " ".join(user_msg.strip().lower().split())
        src_fp = "|".join(
            f"{s.get('document_id')}:v{s.get('version')}"
            for s in (state.get("policy_sources") or [])
        )
        if intent == "GENERAL_TRAVEL_QUESTION":
            raw_k = f"gen:{cfg.provider}:{cfg.model}:{q_norm}"
            resp_cache_ttl = 600
        elif not booking:
            raw_k = f"pubpol:{cfg.provider}:{cfg.model}:{knowledge_scope}:{src_fp}:{q_norm}"
            resp_cache_ttl = 300
        elif flight:
            bag_stage = (bag or {}).get("current_stage", "")
            raw_k = (
                f"pax:{toolbox.user_id}:{booking['id']}:{flight['flight_number']}:"
                f"{flight['status']}:{flight['delay_minutes']}:{bag_stage}:{src_fp}:"
                f"{cfg.provider}:{cfg.model}:{q_norm}"
            )
            resp_cache_ttl = 20
        else:
            raw_k = ""
        if raw_k:
            resp_cache_key = f"agent:resp:{hashlib.sha256(raw_k.encode()).hexdigest()[:24]}"

    cached_llm = cache_manager.get_json(resp_cache_key) if resp_cache_key else None
    if isinstance(cached_llm, dict) and cached_llm.get("reply"):
        reply = str(cached_llm["reply"])
        llm_provider_manager.record_telemetry(cache_hit=True)
        used_provider = str(cached_llm.get("provider") or cfg.provider)
        used_model = str(cached_llm.get("model") or cfg.model)
        cfg = type(cfg)(
            provider=used_provider,
            model=used_model,
            api_key=cfg.api_key,
            base_url=cfg.base_url,
            timeout_seconds=cfg.timeout_seconds,
            max_retries=cfg.max_retries,
            temperature=cfg.temperature,
            is_configured=cfg.is_configured,
            configuration_issue=cfg.configuration_issue,
        )
        traces.append(
            _make_trace(
                "llm_generation",
                {"provider": used_provider, "model": used_model, "cached": True},
                f"Served cached response ({used_provider}/{used_model})",
            )
        )

    if llm is not None and not reply:
        t_llm = _emit_tool_start(toolbox, "llm_generation")
        if state.get("stream_tokens"):
            try:
                token_iter, stream_cfg = llm_provider_manager.stream_chat_tokens(
                    system_prompt=SYSTEM_PROMPT,
                    user_prompt=compact_prompt,
                )
                cfg = stream_cfg
                if token_iter is not None:
                    parts: list[str] = []
                    for tok in token_iter:
                        clean_tok = _strip_emojis(tok)
                        if not clean_tok:
                            continue
                        parts.append(clean_tok)
                        toolbox.emit("assistant_token", {"delta": clean_tok})
                    reply = "".join(parts).strip()
                    if reply:
                        _emit_tool_done(
                            toolbox,
                            "llm_generation",
                            t_llm,
                            detail=f"Streamed via {cfg.provider}/{cfg.model}",
                        )
                        traces.append(
                            _make_trace(
                                "llm_generation",
                                {"provider": cfg.provider, "model": cfg.model},
                                f"Streamed response via {cfg.provider}/{cfg.model}",
                            )
                        )
                    else:
                        mode = "demo_fallback"
                        fallback_reason = "LLM returned an empty response."
                        _emit_tool_done(
                            toolbox,
                            "llm_generation",
                            t_llm,
                            status="warning",
                            detail=fallback_reason,
                        )
                else:
                    mode = "demo_fallback"
                    fallback_reason = cfg.configuration_issue or "LLM streaming unavailable."
                    _emit_tool_done(
                        toolbox,
                        "llm_generation",
                        t_llm,
                        status="warning",
                        detail=fallback_reason,
                    )
            except LLMUpstreamError as exc:
                logger.warning(
                    "LLM streaming unavailable: provider=%s model=%s category=%s status=%s duration_ms=%d",
                    exc.provider,
                    exc.model,
                    exc.category,
                    exc.http_status,
                    exc.duration_ms,
                )
                mode = "demo_fallback"
                fallback_reason = str(exc)
                _emit_tool_done(
                    toolbox,
                    "llm_generation",
                    t_llm,
                    status="warning",
                    detail=fallback_reason,
                )
                traces.append(
                    _make_trace(
                        "llm_generation",
                        {"provider": exc.provider, "model": exc.model},
                        f"Fallback ({fallback_reason})",
                        ok=False,
                    )
                )
            except Exception as exc:
                logger.warning("Unexpected LLM streaming error (%s); falling back.", type(exc).__name__)
                mode = "demo_fallback"
                fallback_reason = "LLM provider error; showing grounded backend summary."
                _emit_tool_done(
                    toolbox,
                    "llm_generation",
                    t_llm,
                    status="warning",
                    detail=fallback_reason,
                )
                traces.append(
                    _make_trace(
                        "llm_generation",
                        {"provider": cfg.provider, "model": cfg.model},
                        fallback_reason,
                        ok=False,
                    )
                )
        else:
            try:
                raw_text, used_cfg = llm_provider_manager.invoke_chat(
                    system_prompt=SYSTEM_PROMPT,
                    user_prompt=compact_prompt,
                    primary_llm=llm,
                    primary_cfg=cfg,
                )
                cfg = used_cfg
                validated = StructuredAssistantOutput(
                    summary=raw_text,
                    recommended_flight_number=(pending_action or {}).get("target_flight_number"),
                    recommended_action=(pending_action or {}).get("action_type"),
                    reasoning="Grounded via LangGraph + pgvector policy RAG",
                )
                reply = _strip_emojis(validated.summary)
                mode = "llm"
                _emit_tool_done(
                    toolbox,
                    "llm_generation",
                    t_llm,
                    detail=f"Generated via {cfg.provider}/{cfg.model}",
                )
                traces.append(
                    _make_trace(
                        "llm_generation",
                        {"provider": cfg.provider, "model": cfg.model},
                        f"Generated response via {cfg.provider}/{cfg.model}",
                    )
                )
            except LLMUpstreamError as exc:
                logger.warning(
                    "LLM invoke unavailable: provider=%s model=%s category=%s status=%s duration_ms=%d",
                    exc.provider,
                    exc.model,
                    exc.category,
                    exc.http_status,
                    exc.duration_ms,
                )
                mode = "demo_fallback"
                fallback_reason = str(exc)
                _emit_tool_done(
                    toolbox,
                    "llm_generation",
                    t_llm,
                    status="warning",
                    detail=fallback_reason,
                )
                traces.append(
                    _make_trace(
                        "llm_generation",
                        {"provider": exc.provider, "model": exc.model},
                        f"Fallback ({fallback_reason})",
                        ok=False,
                    )
                )
            except Exception as exc:
                logger.warning("LLM invoke failed (%s); falling back to deterministic demo mode.", exc)
                mode = "demo_fallback"
                fallback_reason = "LLM provider error; showing grounded summary."
                _emit_tool_done(
                    toolbox,
                    "llm_generation",
                    t_llm,
                    status="warning",
                    detail=fallback_reason,
                )
    elif llm is None:
        mode = "demo_fallback"

    if not reply:
        reply = _build_deterministic_reply(grounded_context, intents, fallback_reason)
    else:
        reply = _strip_emojis(reply)
        if mode == "llm" and not cached_llm:
            llm_provider_manager.record_telemetry(
                input_chars=len(SYSTEM_PROMPT) + len(compact_prompt),
                output_chars=len(reply),
            )
        if mode == "llm" and resp_cache_key and resp_cache_ttl > 0 and not cached_llm:
            cache_manager.set_json(
                resp_cache_key,
                {"reply": reply, "provider": cfg.provider, "model": cfg.model},
                ttl_seconds=resp_cache_ttl,
            )

    # Emit structured cards and approval controls strictly AFTER text generation finishes
    if structured and structured.get("display_mode") != "none":
        toolbox.emit("recovery_recommendation", structured)
    if pending_action:
        toolbox.emit("approval_required", {"pending_action": pending_action})

    _emit_node_done(toolbox, "recommendation_and_approval", t0)
    nodes = _record_node(state, "recommendation_generation")
    if requires_confirmation and "approval_check" not in nodes:
        nodes.append("approval_check")

    return {
        "knowledge_scope": knowledge_scope,
        "pending_action": pending_action,
        "requires_confirmation": requires_confirmation,
        "structured_response": structured,
        "reply": reply,
        "provider": cfg.provider,
        "model": cfg.model,
        "mode": mode,
        "fallback_reason": fallback_reason if mode == "demo_fallback" else None,
        "tool_traces": traces,
        "workflow_nodes": nodes,
    }


def execute_and_verify_node(
    state: RecoveryAgentState, toolbox: AgentBackendToolbox
) -> dict[str, Any]:
    t0 = _emit_node_start(toolbox, "action_execution_and_verify")
    pending = state.get("pending_action")
    cfg = llm_provider_manager.get_config()
    nodes = _record_node(state, "action_execution")

    if not pending:
        _emit_node_done(toolbox, "action_execution_and_verify", t0, detail="No pending action")
        return {
            "requires_confirmation": False,
            "reply": "There is no pending booking or voucher action awaiting confirmation.",
            "provider": cfg.provider,
            "model": cfg.model,
            "mode": "llm" if cfg.is_configured else "demo_fallback",
            "workflow_nodes": nodes,
        }

    if state.get("approval_decision") is False:
        _emit_node_done(toolbox, "action_execution_and_verify", t0, detail="Cancelled by passenger")
        return {
            "pending_action": None,
            "requires_confirmation": False,
            "reply": f"Understood — I cancelled the pending action ({pending['summary']}). Your booking remains unchanged.",
            "provider": cfg.provider,
            "model": cfg.model,
            "mode": "llm" if cfg.is_configured else "demo_fallback",
            "workflow_nodes": [*nodes, "passenger_response"],
        }

    action_type = pending["action_type"]
    traces = list(state.get("tool_traces", []))

    if action_type == "REBOOK_FLIGHT":
        tool_t0 = _emit_tool_start(toolbox, "rebook_flight")
        res = toolbox.rebook_flight(
            booking_id=pending["booking_id"],
            target_flight_ref=pending["target_flight_number"],
            seat_number=pending.get("seat_number"),
            reason="Confirmed via Air sync AI LangGraph Agent",
        )
        _emit_tool_done(
            toolbox,
            "rebook_flight",
            tool_t0,
            detail=f"Rebooked {res['from_flight']} -> {res['to_flight']} Seat {res['seat_number']}",
        )
        traces.append(
            _make_trace(
                "rebook_flight",
                {
                    "booking_id": pending["booking_id"],
                    "target_flight": pending["target_flight_number"],
                    "seat": res["seat_number"],
                },
                f"Rebooked {res['from_flight']} -> {res['to_flight']} Seat {res['seat_number']} (Legacy {res['legacy_sync']['confirmation_code']})",
            )
        )
        v_t0 = _emit_tool_start(toolbox, "get_passenger_booking")
        verified = toolbox.get_passenger_booking(pending["booking_id"])
        _emit_tool_done(
            toolbox,
            "get_passenger_booking",
            v_t0,
            detail=f"Verified PNR {verified['pnr']} on {verified['active_flight']['flight_number']}",
        )
        traces.append(
            _make_trace(
                "get_passenger_booking",
                {"booking_id": pending["booking_id"]},
                f"Verified PNR {verified['pnr']} now on {verified['active_flight']['flight_number']} status={verified['booking_status']}",
            )
        )
        elig = verified["voucher_eligibility"]
        reply = (
            f"### Rebooking Confirmed — {verified['active_flight']['flight_number']}\n"
            f"Your booking **`{verified['pnr']}`** is confirmed onto "
            f"**{verified['active_flight']['flight_number']}** (Seat **{verified['seat_number']}**, "
            f"Gate **{verified['active_flight']['gate']}**).\n\n"
            f"- **Legacy Reservation Sync:** Confirmed (`{res['legacy_sync']['confirmation_code']}` via `{res['legacy_sync']['transport_mode']}`).\n"
            f"- **Updated Boarding Pass:** Issued and ready in **My Trips**.\n"
            + (
                f"- **Voucher Eligibility:** Eligible for {', '.join(elig['eligible_types'])} vouchers due to the disruption."
                if elig["eligible"]
                else ""
            )
        )
        toolbox.emit("action_completed", {"action_type": "REBOOK_FLIGHT", "booking": verified})
        _emit_node_done(toolbox, "action_execution_and_verify", t0, detail="Rebooked & verified")
        return {
            "passenger_context": verified,
            "prior_passenger_context": verified,
            "flight_status": verified["active_flight"],
            "execution_result": res,
            "verification_result": verified,
            "pending_action": None,
            "requires_confirmation": False,
            "tool_traces": traces,
            "reply": reply,
            "provider": cfg.provider,
            "model": cfg.model,
            "mode": "llm" if cfg.is_configured else "demo_fallback",
            "workflow_nodes": [*nodes, "result_verification", "passenger_response"],
        }

    if action_type == "ISSUE_VOUCHER":
        v_t0 = _emit_tool_start(toolbox, "issue_voucher")
        voucher = toolbox.issue_voucher(
            booking_id=pending["booking_id"],
            voucher_type=pending.get("voucher_type") or "MEAL",
        )
        _emit_tool_done(toolbox, "issue_voucher", v_t0, detail=f"Issued {voucher['voucher_code']}")
        traces.append(
            _make_trace(
                "issue_voucher",
                {"booking_id": pending["booking_id"], "voucher_type": voucher["voucher_type"]},
                f"Issued {voucher['voucher_code']} (₹{voucher['amount']})",
            )
        )
        reply = (
            f"### Voucher Issued\n"
            f"Your **{voucher['voucher_type']}** voucher **`{voucher['voucher_code']}`** "
            f"worth **₹{voucher['amount']}** is now ready in your Voucher Wallet."
        )
        toolbox.emit("action_completed", {"action_type": "ISSUE_VOUCHER", "voucher": voucher})
        _emit_node_done(toolbox, "action_execution_and_verify", t0, detail="Voucher issued")
        return {
            "execution_result": voucher,
            "verification_result": voucher,
            "pending_action": None,
            "requires_confirmation": False,
            "tool_traces": traces,
            "reply": reply,
            "provider": cfg.provider,
            "model": cfg.model,
            "mode": "llm" if cfg.is_configured else "demo_fallback",
            "workflow_nodes": [*nodes, "result_verification", "passenger_response"],
        }

    _emit_node_done(toolbox, "action_execution_and_verify", t0)
    return {
        "pending_action": None,
        "requires_confirmation": False,
        "reply": "Unsupported pending action.",
        "workflow_nodes": [*nodes, "passenger_response"],
    }

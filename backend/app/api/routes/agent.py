"""AI Recovery Assistant (LangGraph) REST & SSE Streaming routes."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from app.agent.embeddings import embedding_client
from app.agent.graph import run_agent_turn
from app.agent.providers import llm_provider_manager
from app.core.database import db_manager, get_db
from app.core.security import get_current_user
from app.integrations.kafka_bus import event_bus
from app.models.entities import User
from app.schemas.schemas import AgentChatRequest, AgentChatResponse, AgentConfirmRequest
from app.services.rag_service import get_rag_stats
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["AI Recovery Agent"])


@router.get("/status")
def get_agent_status():
    return {
        **llm_provider_manager.check_status(),
        "embeddings": embedding_client.check_status(),
        "rag": get_rag_stats(),
    }


def _agent_response_from_state(res: dict[str, Any], default_intent: str) -> AgentChatResponse:
    booking = res.get("passenger_context") or {}
    flight = res.get("flight_status") or booking.get("active_flight") or {}
    return AgentChatResponse(
        thread_id=res["thread_id"],
        reply=res["reply"],
        provider=res["provider"],
        model=res["model"],
        mode=res["mode"],
        fallback_reason=res.get("fallback_reason"),
        intent=res.get("intent", default_intent),
        intents=res.get("intents", []),
        knowledge_scope=res.get("knowledge_scope", "BOOKING_OPERATIONS"),
        active_airline_code=booking.get("airline_code"),
        active_airline_name=booking.get("airline_name"),
        flight_number=flight.get("flight_number"),
        flight_status=flight.get("status"),
        policy_verified=bool(res.get("policy_verified")),
        policy_sources=res.get("policy_sources", []),
        requires_confirmation=bool(res.get("requires_confirmation")),
        pending_action=res.get("pending_action"),
        tool_traces=res.get("tool_traces", []),
        workflow_nodes=res.get("workflow_nodes", []),
        structured_response=res.get("structured_response"),
        elapsed_ms=res.get("latency_ms"),
    )


async def _publish_execution_events(exec_res: dict[str, Any] | None, user_id: str) -> None:
    if not exec_res:
        return
    if "booking" in exec_res:
        await event_bus.publish(
            topic="booking-events",
            event_type="BOOKING_REBOOKED",
            payload={
                "pnr": exec_res["booking"]["pnr"],
                "airline_id": exec_res.get("airline_id"),
                "user_id": exec_res.get("user_id") or user_id,
                "from_flight": exec_res["from_flight"],
                "to_flight": exec_res["to_flight"],
                "seat_number": exec_res["seat_number"],
                "legacy_confirmation": exec_res["legacy_sync"]["confirmation_code"],
            },
        )
    elif "voucher_code" in exec_res:
        await event_bus.publish(
            topic="voucher-events",
            event_type="VOUCHER_ISSUED",
            payload={**exec_res, "user_id": user_id},
        )


def _format_sse(event_type: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, default=str)
    return f"event: {event_type}\ndata: {payload}\n\n"


def _stream_agent_sse(
    *,
    request: Request,
    user_id: str,
    fallback_user: User,
    fallback_db: Session,
    message: str,
    booking_id: str | None,
    thread_id: str | None,
    approval_decision: bool | None,
    default_intent: str,
) -> StreamingResponse:
    async def event_generator() -> AsyncIterator[str]:
        req_id = str(uuid.uuid4())
        started_ts = time.perf_counter()
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

        def emit_sink(event_type: str, payload: dict[str, Any]) -> None:
            loop.call_soon_threadsafe(
                queue.put_nowait,
                (
                    event_type,
                    {
                        "request_id": req_id,
                        "timestamp": time.time(),
                        "elapsed_ms": int((time.perf_counter() - started_ts) * 1000),
                        **payload,
                    },
                ),
            )

        yield _format_sse(
            "request_started",
            {
                "request_id": req_id,
                "timestamp": time.time(),
                "elapsed_ms": 0,
                "label": "Starting Air sync AI assistant",
            },
        )

        def worker() -> dict[str, Any]:
            if db_manager.SessionLocal is not None:
                wdb = db_manager.SessionLocal()
                try:
                    wuser = wdb.query(User).filter(User.id == user_id).first() or fallback_user
                    return run_agent_turn(
                        db=wdb,
                        user=wuser,
                        message=message,
                        booking_id=booking_id,
                        thread_id=thread_id,
                        approval_decision=approval_decision,
                        event_sink=emit_sink,
                        stream_tokens=True,
                    )
                finally:
                    wdb.close()
            return run_agent_turn(
                db=fallback_db,
                user=fallback_user,
                message=message,
                booking_id=booking_id,
                thread_id=thread_id,
                approval_decision=approval_decision,
                event_sink=emit_sink,
                stream_tokens=True,
            )

        task = asyncio.create_task(asyncio.to_thread(worker))

        def _done_cb(_fut: asyncio.Future[Any]) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, None)

        task.add_done_callback(_done_cb)

        try:
            while True:
                if await request.is_disconnected():
                    task.cancel()
                    break
                item = await queue.get()
                if item is None:
                    break
                ev_type, ev_payload = item
                yield _format_sse(ev_type, ev_payload)

            if not task.cancelled():
                res = await task
                await _publish_execution_events(res.get("execution_result"), user_id)
                final_payload = _agent_response_from_state(res, default_intent).model_dump()
                yield _format_sse(
                    "assistant_message_completed",
                    {
                        "request_id": req_id,
                        "timestamp": time.time(),
                        "elapsed_ms": int((time.perf_counter() - started_ts) * 1000),
                        "response": final_payload,
                    },
                )
        except ValueError as exc:
            logger.warning("Agent stream validation error (%s): %s", req_id, exc)
            yield _format_sse(
                "request_error",
                {
                    "request_id": req_id,
                    "message": str(exc),
                },
            )
        except PermissionError:
            logger.warning("Agent stream authorization error (%s)", req_id)
            yield _format_sse(
                "request_error",
                {
                    "request_id": req_id,
                    "message": "You do not have permission to access this booking.",
                },
            )
        except asyncio.CancelledError:
            logger.info("Agent SSE stream cancelled by client (%s)", req_id)
        except Exception:
            logger.exception("Unexpected agent SSE stream failure (%s)", req_id)
            yield _format_sse(
                "request_error",
                {
                    "request_id": req_id,
                    "message": "Unable to complete your request right now. Please try again shortly.",
                },
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/chat", response_model=AgentChatResponse)
async def agent_chat(
    payload: AgentChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        res = run_agent_turn(
            db=db,
            user=current_user,
            message=payload.message,
            booking_id=payload.booking_id,
            thread_id=payload.thread_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    await _publish_execution_events(res.get("execution_result"), current_user.id)
    return _agent_response_from_state(res, "GENERAL_STATUS")


@router.post("/chat/stream")
async def agent_chat_stream(
    payload: AgentChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _stream_agent_sse(
        request=request,
        user_id=current_user.id,
        fallback_user=current_user,
        fallback_db=db,
        message=payload.message,
        booking_id=payload.booking_id,
        thread_id=payload.thread_id,
        approval_decision=None,
        default_intent="GENERAL_STATUS",
    )


@router.post("/confirm", response_model=AgentChatResponse)
async def agent_confirm(
    payload: AgentConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        res = run_agent_turn(
            db=db,
            user=current_user,
            message="confirm" if payload.approved else "reject",
            booking_id=payload.booking_id,
            thread_id=payload.thread_id,
            approval_decision=payload.approved,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    await _publish_execution_events(res.get("execution_result"), current_user.id)
    return _agent_response_from_state(res, "CONFIRM_ACTION")


@router.post("/confirm/stream")
async def agent_confirm_stream(
    payload: AgentConfirmRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _stream_agent_sse(
        request=request,
        user_id=current_user.id,
        fallback_user=current_user,
        fallback_db=db,
        message="confirm" if payload.approved else "reject",
        booking_id=payload.booking_id,
        thread_id=payload.thread_id,
        approval_decision=payload.approved,
        default_intent="CONFIRM_ACTION",
    )

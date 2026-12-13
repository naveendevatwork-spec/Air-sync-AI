"""Background event workers routing tenant-isolated & passenger-specific updates."""

from __future__ import annotations

import logging
from typing import Any

from app.integrations.kafka_bus import event_bus
from app.integrations.redis_cache import cache_manager
from app.integrations.websocket_hub import ws_hub
from app.monitoring.metrics import metrics_recorder

logger = logging.getLogger(__name__)


async def handle_flight_event(envelope: dict[str, Any]) -> None:
    payload = envelope.get("payload", {})
    cache_manager.invalidate("flights:", "ops:overview")
    airline_id = payload.get("airline_id")
    # Passengers viewing flight status see public flight updates; staff updates stay airline-scoped
    await ws_hub._send_filtered(
        "flight_update",
        payload,
        lambda meta: meta.get("role") == "passenger"
        or (meta.get("role") == "staff" and meta.get("airline_id") == airline_id),
    )

    status = payload.get("status")
    if status in {"DELAYED", "CANCELLED"}:
        await event_bus.publish(
            topic="passenger-notifications",
            event_type="DISRUPTION_ALERT",
            payload={
                "airline_id": airline_id,
                "flight_number": payload.get("flight_number"),
                "status": status,
                "delay_minutes": payload.get("delay_minutes", 0),
                "message": (
                    f"Flight {payload.get('flight_number')} is {status}"
                    + (
                        f" by {payload.get('delay_minutes')} mins."
                        if payload.get("delay_minutes")
                        else "."
                    )
                    + " Open Disruption Recovery or ask the AI Assistant."
                ),
            },
            idempotency_key=f"notif-{envelope['event_id']}",
        )


async def handle_booking_event(envelope: dict[str, Any]) -> None:
    payload = envelope.get("payload", {})
    cache_manager.invalidate("flights:", "ops:overview")
    airline_id = payload.get("airline_id")
    user_id = payload.get("user_id")
    if airline_id:
        await ws_hub.send_to_airline(airline_id, "booking_update", payload)
    if user_id:
        await ws_hub.send_to_user(user_id, "booking_update", payload)


async def handle_voucher_event(envelope: dict[str, Any]) -> None:
    payload = envelope.get("payload", {})
    cache_manager.invalidate("ops:overview")
    airline_id = payload.get("airline_id")
    user_id = payload.get("user_id")
    if airline_id:
        await ws_hub.send_to_airline(airline_id, "voucher_update", payload)
    if user_id:
        await ws_hub.send_to_user(user_id, "voucher_update", payload)


async def handle_baggage_event(envelope: dict[str, Any]) -> None:
    payload = envelope.get("payload", {})
    cache_manager.invalidate("ops:overview")
    airline_id = payload.get("airline_id")
    user_id = payload.get("user_id")
    if airline_id:
        await ws_hub.send_to_airline(airline_id, "baggage_update", payload)
    if user_id:
        await ws_hub.send_to_user(user_id, "baggage_update", payload)


async def handle_passenger_notification(envelope: dict[str, Any]) -> None:
    payload = envelope.get("payload", {})
    metrics_recorder.add_log(
        "INFO",
        "NotificationWorker",
        payload.get("message", "Notification dispatched"),
        payload,
    )
    user_id = payload.get("user_id")
    airline_id = payload.get("airline_id")
    if user_id:
        await ws_hub.send_to_user(user_id, "passenger_notification", payload)
    elif airline_id:
        await ws_hub.send_to_airline(airline_id, "passenger_notification", payload)


def register_event_workers() -> None:
    event_bus.register_handler("flight-events", handle_flight_event)
    event_bus.register_handler("booking-events", handle_booking_event)
    event_bus.register_handler("voucher-events", handle_voucher_event)
    event_bus.register_handler("baggage-events", handle_baggage_event)
    event_bus.register_handler("passenger-notifications", handle_passenger_notification)

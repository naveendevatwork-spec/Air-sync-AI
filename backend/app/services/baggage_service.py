"""MongoDB Atlas-backed multi-airline baggage tracking service."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.integrations.mongodb_store import mongo_store
from app.models.entities import AuditLog, PassengerProfile, PNRBooking, User
from app.services.recovery_service import create_notification, serialize_notification
from sqlalchemy.orm import Session, joinedload

logger = logging.getLogger(__name__)


def get_baggage_record(db: Session, baggage_tag: str) -> dict[str, Any]:
    booking = (
        db.query(PNRBooking)
        .options(
            joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
            joinedload(PNRBooking.active_flight),
            joinedload(PNRBooking.airline),
        )
        .filter(PNRBooking.baggage_tag == baggage_tag.strip().upper())
        .first()
    )
    if not booking:
        raise ValueError(f"Baggage tag '{baggage_tag}' not found.")

    events = mongo_store.get_events_by_tag(booking.baggage_tag)
    latest = events[-1] if events else None
    current_stage = latest["stage"] if latest else "NOT_RECEIVED"
    exception_stages = {"EXCEPTION", "DELAYED", "MISROUTED", "MISSING"}
    transfer_status = (
        "REROUTED"
        if any(e["stage"] == "TRANSFER" for e in events)
        else ("EXCEPTION" if current_stage in exception_stages else "ON_SCHEDULE")
    )

    return {
        "baggage_tag": booking.baggage_tag,
        "pnr": booking.pnr,
        "airline_id": booking.airline_id,
        "airline_code": booking.airline.code if booking.airline else booking.active_flight.airline_code,
        "passenger_name": booking.passenger.user.full_name,
        "associated_flight": booking.active_flight.flight_number,
        "current_stage": current_stage,
        "current_location": latest["location"]
        if latest
        else f"Awaiting drop-off at {booking.active_flight.origin_code}",
        "transfer_status": transfer_status,
        "last_scan": latest["timestamp"] if latest else booking.created_at.isoformat(),
        "is_simulated": True,
        "events": events,
    }


def list_all_baggage_records(
    db: Session,
    query_str: str | None = None,
    airline_id: str | None = None,
    flight_number: str | None = None,
) -> list[dict[str, Any]]:
    query = db.query(PNRBooking).options(
        joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
        joinedload(PNRBooking.active_flight),
        joinedload(PNRBooking.airline),
    )
    if airline_id:
        query = query.filter(PNRBooking.airline_id == airline_id)
    bookings = query.all()

    records = []
    q = query_str.strip().upper() if query_str else None
    fn_filter = flight_number.strip().upper() if flight_number else None
    for b in bookings:
        if fn_filter and b.active_flight.flight_number != fn_filter:
            continue
        if (
            q
            and q not in b.baggage_tag.upper()
            and q not in b.pnr.upper()
            and q not in b.passenger.user.full_name.upper()
            and q not in b.active_flight.flight_number.upper()
        ):
            continue
        records.append(get_baggage_record(db, b.baggage_tag))
    return records


def record_baggage_scan(
    db: Session,
    *,
    baggage_tag: str,
    stage: str,
    location: str,
    flight_number: str | None,
    transfer_flight_number: str | None,
    notes: str,
    scanner_id: str,
    actor: User,
    airport_code: str | None = None,
    terminal: str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    booking = (
        db.query(PNRBooking)
        .options(
            joinedload(PNRBooking.passenger),
            joinedload(PNRBooking.active_flight),
            joinedload(PNRBooking.airline),
        )
        .filter(PNRBooking.baggage_tag == baggage_tag.strip().upper())
        .first()
    )
    if not booking:
        raise ValueError(f"Baggage tag '{baggage_tag}' not found.")
    if actor.role == "staff" and actor.airline_id and booking.airline_id != actor.airline_id:
        raise PermissionError("Baggage tag belongs to a different airline.")

    active_fn = flight_number or booking.active_flight.flight_number
    airline_code = booking.airline.code if booking.airline else booking.active_flight.airline_code
    loc_parts = [p for p in [airport_code.upper() if airport_code else None, terminal] if p]
    formatted_location = location.strip() or f"{booking.active_flight.origin_code} Terminal {booking.active_flight.terminal}"
    if loc_parts and not any(p.lower() in formatted_location.lower() for p in loc_parts):
        formatted_location = f"{' '.join(loc_parts)} — {formatted_location}"
    if timestamp is None:
        now_dt = datetime.now(timezone.utc)
        existing = mongo_store.get_events_by_tag(booking.baggage_tag)
        if existing:
            try:
                last_dt = datetime.fromisoformat(str(existing[-1]["timestamp"]))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                if last_dt >= now_dt:
                    now_dt = last_dt + timedelta(seconds=1)
            except (TypeError, ValueError) as exc:
                logger.debug("Skipping monotonic baggage timestamp adjustment: %s", exc)
        timestamp = now_dt.isoformat()

    event = mongo_store.insert_scan_event(
        baggage_tag=booking.baggage_tag,
        pnr=booking.pnr,
        airline_id=booking.airline_id,
        airline_code=airline_code,
        flight_number=active_fn,
        stage=stage,
        location=formatted_location,
        airport_code=airport_code,
        terminal=terminal,
        timestamp=timestamp,
        scanner_id=scanner_id,
        notes=notes or f"Simulated scan at {formatted_location} ({stage})",
        transfer_flight_number=transfer_flight_number,
        is_simulated=True,
        metadata={"recorded_by": actor.email, "role": actor.role},
    )
    db.add(
        AuditLog(
            actor_id=actor.id,
            actor_role=actor.role,
            airline_id=booking.airline_id,
            action="BAGGAGE_SCAN_RECORDED",
            resource_type="baggage",
            resource_id=booking.baggage_tag,
            details=f"stage={stage}, location={location}, flight={active_fn}",
        )
    )
    notif = create_notification(
        db,
        user_id=booking.passenger.user_id,
        airline_id=booking.airline_id,
        booking_id=booking.id,
        flight_id=booking.active_flight_id,
        audience="PASSENGER",
        notification_type="BAGGAGE_UPDATE",
        title=f"Baggage {stage.replace('_', ' ').title()}",
        message=f"Bag {booking.baggage_tag} ({active_fn}) is now {stage.replace('_', ' ')} at {formatted_location}.",
    )
    db.commit()
    return {
        "event": event,
        "record": get_baggage_record(db, booking.baggage_tag),
        "user_id": booking.passenger.user_id,
        "notification": serialize_notification(notif),
    }

"""Smart multi-strategy recovery offer engine and persistent notifications."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models.entities import (
    DisruptionEvent,
    Notification,
    PNRBooking,
    RecoveryOffer,
)
from app.services.voucher_service import evaluate_voucher_eligibility
from sqlalchemy.orm import Session, joinedload


def create_notification(
    db: Session,
    *,
    notification_type: str,
    title: str,
    message: str,
    audience: str = "PASSENGER",
    user_id: str | None = None,
    airline_id: str | None = None,
    booking_id: str | None = None,
    flight_id: str | None = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        airline_id=airline_id,
        booking_id=booking_id,
        flight_id=flight_id,
        audience=audience,
        notification_type=notification_type,
        title=title,
        message=message,
    )
    db.add(notif)
    return notif


def serialize_notification(n: Notification) -> dict[str, Any]:
    return {
        "id": n.id,
        "user_id": n.user_id,
        "airline_id": n.airline_id,
        "booking_id": n.booking_id,
        "flight_id": n.flight_id,
        "audience": n.audience,
        "notification_type": n.notification_type,
        "title": n.title,
        "message": n.message,
        "is_read": n.is_read,
        "created_at": n.created_at.isoformat(),
    }


def serialize_recovery_offer(o: RecoveryOffer, pnr: str | None = None) -> dict[str, Any]:
    vouchers = [v.strip() for v in (o.included_vouchers or "").split(",") if v.strip()]
    return {
        "id": o.id,
        "airline_id": o.airline_id,
        "booking_id": o.booking_id,
        "pnr": pnr or (o.booking.pnr if o.booking else None),
        "target_flight_ref": o.target_flight_ref,
        "target_flight_number": o.target_flight_number,
        "target_airline_code": o.target_airline_code,
        "target_airline_name": o.target_airline_name,
        "strategy": o.strategy,
        "departure_time": o.departure_time.isoformat(),
        "arrival_time": o.arrival_time.isoformat(),
        "delay_relative_minutes": o.delay_relative_minutes,
        "duration_minutes": o.duration_minutes,
        "connection_details": o.connection_details,
        "seats_available": o.seats_available,
        "recovery_cost": o.recovery_cost,
        "included_vouchers": vouchers,
        "suitability_score": o.suitability_score,
        "recommendation_reason": o.recommendation_reason,
        "data_source": o.data_source,
        "status": o.status,
        "created_at": o.created_at.isoformat(),
        "responded_at": o.responded_at.isoformat() if o.responded_at else None,
    }


def generate_recovery_offers_for_booking(
    db: Session,
    *,
    booking: PNRBooking,
    disruption_event: DisruptionEvent | None = None,
) -> list[RecoveryOffer]:
    """Build up to 3 categorized recovery options (FASTEST, BALANCED, FLEXIBLE)."""
    from app.services.flight_service import search_alternative_flights

    # Expire prior pending offers for this booking before generating fresh ones
    prior_pending = (
        db.query(RecoveryOffer)
        .filter(RecoveryOffer.booking_id == booking.id, RecoveryOffer.status == "PENDING")
        .all()
    )
    for old in prior_pending:
        old.status = "EXPIRED"

    airline = booking.airline or booking.active_flight.airline
    allow_interline = airline.allow_interline_rebooking if airline else True
    alts = search_alternative_flights(db, booking, include_external=True)

    # Filter out interline alternatives if airline policy disallows interline rebooking
    if not allow_interline:
        same_carrier = [a for a in alts if a["airline_code"] == booking.active_flight.airline_code]
        if same_carrier:
            alts = same_carrier

    if not alts:
        return []

    elig = evaluate_voucher_eligibility(booking)
    voucher_list = elig.get("eligible_types", [])
    voucher_csv = ",".join(voucher_list)
    orig_arr = booking.active_flight.scheduled_arrival
    if orig_arr.tzinfo is None:
        orig_arr = orig_arr.replace(tzinfo=timezone.utc)

    def _make_offer(cand: dict[str, Any], strategy: str, reason_prefix: str) -> RecoveryOffer:
        dep_dt = datetime.fromisoformat(str(cand["estimated_departure"]))
        arr_dt = datetime.fromisoformat(str(cand["estimated_arrival"]))
        if dep_dt.tzinfo is None:
            dep_dt = dep_dt.replace(tzinfo=timezone.utc)
        if arr_dt.tzinfo is None:
            arr_dt = arr_dt.replace(tzinfo=timezone.utc)
        rel_min = int((arr_dt - orig_arr).total_seconds() // 60)
        stops = int(cand.get("stops") or 0)
        conn_desc = (
            "Nonstop direct"
            if stops == 0
            else f"{stops} stop ({', '.join(cand.get('via_airports', [])) or 'Connecting'})"
        )
        return RecoveryOffer(
            airline_id=booking.airline_id,
            disruption_event_id=disruption_event.id if disruption_event else None,
            booking_id=booking.id,
            target_flight_ref=str(cand["id"]),
            target_flight_number=str(cand["flight_number"]),
            target_airline_code=str(cand["airline_code"]),
            target_airline_name=str(cand.get("airline_name") or cand["airline_code"]),
            strategy=strategy,
            departure_time=dep_dt,
            arrival_time=arr_dt,
            delay_relative_minutes=rel_min,
            duration_minutes=int(cand.get("duration_minutes") or 180),
            connection_details=conn_desc,
            seats_available=int(cand.get("available_seats") or 1),
            recovery_cost=float(cand.get("fare_difference") or 0.0),
            included_vouchers=voucher_csv,
            suitability_score=int(cand.get("suitability_score") or 85),
            recommendation_reason=f"{reason_prefix}: {cand.get('recommendation_reason', '')}",
            data_source=str(cand.get("data_source") or "SYNTHETIC_DB"),
            status="PENDING",
        )

    offers: list[RecoveryOffer] = []
    used_flight_numbers: set[str] = set()

    # 1. FASTEST: Earliest arrival time
    by_earliest = sorted(alts, key=lambda a: (str(a["estimated_arrival"]), int(a.get("stops", 0))))
    fastest_cand = by_earliest[0]
    offers.append(
        _make_offer(
            fastest_cand,
            "FASTEST",
            "Fastest Recovery (earliest arrival & minimal disruption)",
        )
    )
    used_flight_numbers.add(fastest_cand["flight_number"])

    # 2. BALANCED: Prefer same operating airline & zero-cost / high suitability
    same_airline_pool = [
        a
        for a in alts
        if a["flight_number"] not in used_flight_numbers
        and a["airline_code"] == booking.active_flight.airline_code
    ]
    balanced_pool = same_airline_pool or [
        a for a in alts if a["flight_number"] not in used_flight_numbers
    ]
    if balanced_pool:
        balanced_cand = sorted(
            balanced_pool, key=lambda a: (-int(a["suitability_score"]), float(a["fare_difference"]))
        )[0]
        offers.append(
            _make_offer(
                balanced_cand,
                "BALANCED",
                "Balanced Recovery (carrier continuity & zero/low cost)",
            )
        )
        used_flight_numbers.add(balanced_cand["flight_number"])

    # 3. FLEXIBLE: Later departure or connecting route with full voucher assistance
    later_pool = [a for a in alts if a["flight_number"] not in used_flight_numbers]
    if later_pool:
        flex_cand = sorted(later_pool, key=lambda a: str(a["estimated_departure"]), reverse=True)[0]
        offers.append(
            _make_offer(
                flex_cand,
                "FLEXIBLE",
                "Flexible Recovery (later departure with passenger assistance)",
            )
        )

    db.add_all(offers)
    booking.recovery_status = "OFFERED"
    return offers


def get_offers_for_booking(db: Session, booking_id: str) -> list[RecoveryOffer]:
    return (
        db.query(RecoveryOffer)
        .options(joinedload(RecoveryOffer.booking))
        .filter(RecoveryOffer.booking_id == booking_id)
        .order_by(RecoveryOffer.created_at.desc())
        .all()
    )

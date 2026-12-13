"""Airline Operations Staff dashboard API routes (strict airline-level tenant isolation)."""

from __future__ import annotations

import logging

from app.core.database import get_db
from app.core.security import require_staff_airline
from app.integrations.kafka_bus import event_bus
from app.integrations.legacy_soap_adapter import legacy_soap_adapter
from app.integrations.mongodb_store import BaggageStoreUnavailableError
from app.integrations.oag_client import oag_client
from app.integrations.redis_cache import cache_manager
from app.models.entities import (
    AuditLog,
    DisruptionEvent,
    Flight,
    FlightSeat,
    Notification,
    PassengerProfile,
    PNRBooking,
    RebookingHistory,
    RecoveryOffer,
    User,
    Voucher,
)
from app.schemas.schemas import (
    AirlineSettingsUpdateRequest,
    BaggageScanCreateRequest,
    FlightCreateRequest,
    FlightDisruptionRequest,
    FlightUpdateRequest,
    StaffBookingUpdateRequest,
    VoucherIssueRequest,
    VoucherRedeemRequest,
)
from app.services.baggage_service import list_all_baggage_records, record_baggage_scan
from app.services.flight_service import (
    apply_flight_disruption,
    compute_ops_overview,
    create_flight,
    get_flight_by_id_or_number,
    list_flights,
    search_alternative_flights,
    serialize_flight,
    sync_oag_flights_for_airline,
    sync_oag_route_flights_for_airline,
    update_flight_details,
)
from app.services.recovery_service import (
    create_notification,
    serialize_notification,
    serialize_recovery_offer,
)
from app.services.voucher_service import (
    evaluate_voucher_eligibility,
    issue_voucher_for_booking,
    redeem_voucher_by_code,
    serialize_voucher,
)
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

router = APIRouter(prefix="/ops", tags=["Airline Operations"])
staff_only = require_staff_airline
logger = logging.getLogger(__name__)


def _ensure_airline_flight(db: Session, flight_ref: str, staff_user: User) -> Flight:
    flight = get_flight_by_id_or_number(db, flight_ref)
    if not flight:
        raise HTTPException(status_code=404, detail=f"Flight '{flight_ref}' not found.")
    if flight.airline_id != staff_user.airline_id:
        raise HTTPException(
            status_code=403,
            detail="Access denied: flight belongs to another airline.",
        )
    return flight


def _ensure_airline_booking(db: Session, booking_ref: str, staff_user: User) -> PNRBooking:
    booking = (
        db.query(PNRBooking)
        .options(
            joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
            joinedload(PNRBooking.airline),
            joinedload(PNRBooking.active_flight).joinedload(Flight.airline),
            joinedload(PNRBooking.active_flight).joinedload(Flight.origin),
            joinedload(PNRBooking.active_flight).joinedload(Flight.destination),
            joinedload(PNRBooking.vouchers).joinedload(Voucher.redemption),
            joinedload(PNRBooking.rebooking_history),
            joinedload(PNRBooking.recovery_offers),
        )
        .filter((PNRBooking.id == booking_ref) | (PNRBooking.pnr == booking_ref.upper()))
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail=f"Booking '{booking_ref}' not found.")
    if booking.airline_id != staff_user.airline_id:
        raise HTTPException(
            status_code=403,
            detail="Access denied: booking belongs to another airline.",
        )
    return booking


@router.get("/overview")
def get_ops_overview(
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    cache_key = f"ops:overview:{staff_user.airline_id}"
    cached = cache_manager.get_json(cache_key)
    if cached is not None:
        return cached
    data = compute_ops_overview(db, staff_user.airline)
    cache_manager.set_json(cache_key, data, ttl_seconds=10)
    return data


@router.get("/flights")
def staff_list_flights(
    origin: str | None = None,
    destination: str | None = None,
    date: str | None = None,
    status: str | None = None,
    q: str | None = None,
    include_oag: bool = False,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    if include_oag and origin and destination and staff_user.airline:
        try:
            sync_oag_route_flights_for_airline(
                db,
                airline=staff_user.airline,
                origin_code=origin,
                destination_code=destination,
                date_str=date,
                limit=10,
            )
        except Exception as exc:
            logger.warning("OAG route sync skipped: %s", exc)

    flights = list_flights(
        db,
        origin=origin,
        destination=destination,
        airline_id=staff_user.airline_id,
        date_str=date,
    )
    if status:
        target = status.upper()
        flights = [f for f in flights if f["status"] == target]
    if q:
        needle = q.strip().upper()
        flights = [
            f
            for f in flights
            if needle in f["flight_number"].upper()
            or needle in f["origin_code"].upper()
            or needle in f["destination_code"].upper()
            or needle in str(f.get("gate") or "").upper()
        ]
    from sqlalchemy import func

    counts = dict(
        db.query(PNRBooking.active_flight_id, func.count(PNRBooking.id))
        .filter(
            (PNRBooking.airline_id == staff_user.airline_id)
            | (PNRBooking.rebooking_history.any(RebookingHistory.airline_id == staff_user.airline_id))
        )
        .group_by(PNRBooking.active_flight_id)
        .all()
    )
    return [{**f, "booked_passengers": int(counts.get(f["id"], 0))} for f in flights]


@router.get("/flights/external")
def staff_list_external_oag_flights(
    origin: str | None = None,
    destination: str | None = None,
    departure_date: str | None = None,
    limit: int = 10,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    from datetime import datetime, timezone

    from sqlalchemy import func

    dep_date = (departure_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
    if not oag_client.is_service_ready("flight_info"):
        return {"enabled": False, "source": "OAG_LIVE", "flights": []}
    try:
        if origin and destination:
            items = oag_client.get_flight_instances(
                origin_code=origin.upper(),
                destination_code=destination.upper(),
                departure_date=dep_date,
                limit=min(max(limit, 1), 15),
            )
        else:
            items = oag_client.get_carrier_flights(
                staff_user.airline.code,
                departure_date=dep_date,
                limit=min(max(limit, 1), 15),
            )
    except Exception:
        items = []

    db_flights = (
        db.query(Flight)
        .filter(Flight.airline_id == staff_user.airline_id)
        .all()
    )
    by_fn = {f.flight_number: f for f in db_flights}
    counts = dict(
        db.query(PNRBooking.active_flight_id, func.count(PNRBooking.id))
        .filter(PNRBooking.airline_id == staff_user.airline_id)
        .group_by(PNRBooking.active_flight_id)
        .all()
    )

    enriched = []
    for item in items:
        fn = str(item.get("flight_number") or "").upper()
        matched = by_fn.get(fn)
        enriched.append(
            {
                **item,
                "already_synced": matched is not None,
                "db_flight_id": matched.id if matched else None,
                "db_status": matched.status if matched else None,
                "booked_passengers": int(counts.get(matched.id, 0)) if matched else 0,
            }
        )
    return {
        "enabled": True,
        "source": "OAG_FLIGHT_INFO",
        "carrier_code": staff_user.airline.code,
        "flights": enriched,
    }


@router.post("/flights/sync-oag")
async def staff_sync_oag_flights(
    limit: int = 10,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    synced = sync_oag_flights_for_airline(
        db,
        airline=staff_user.airline,
        limit=min(max(limit, 1), 15),
    )
    if synced:
        await event_bus.publish(
            topic="flight-events",
            event_type="OAG_FLIGHTS_SYNCED",
            payload={
                "airline_id": staff_user.airline_id,
                "airline_code": staff_user.airline.code,
                "count": len(synced),
            },
        )
    return {"synced_count": len(synced), "flights": synced}


@router.post("/flights", status_code=201)
async def staff_create_flight(
    payload: FlightCreateRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        flight = create_flight(
            db,
            flight_number=payload.flight_number,
            airline=staff_user.airline,
            origin_code=payload.origin_code,
            destination_code=payload.destination_code,
            scheduled_departure=payload.scheduled_departure,
            scheduled_arrival=payload.scheduled_arrival,
            terminal=payload.terminal,
            gate=payload.gate,
            aircraft_type=payload.aircraft_type,
            stops=payload.stops,
            base_fare=payload.base_fare,
            seat_count=payload.seat_count,
            actor_id=staff_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    data = serialize_flight(flight)
    await event_bus.publish(topic="flight-events", event_type="FLIGHT_CREATED", payload=data)
    return data


@router.patch("/flights/{flight_ref}")
async def staff_update_flight(
    flight_ref: str,
    payload: FlightUpdateRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    flight = _ensure_airline_flight(db, flight_ref, staff_user)
    try:
        updated, notifs = update_flight_details(
            db,
            flight=flight,
            updates=payload.model_dump(exclude_none=True),
            actor_id=staff_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    data = serialize_flight(updated)
    await event_bus.publish(topic="flight-events", event_type="FLIGHT_STATUS_UPDATED", payload=data)
    for n in notifs:
        await event_bus.publish(topic="passenger-notifications", event_type="PASSENGER_ALERT", payload=n)
    return data


@router.get("/flights/{flight_ref}/details")
def staff_flight_details(
    flight_ref: str,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    flight = _ensure_airline_flight(db, flight_ref, staff_user)
    bookings = (
        db.query(PNRBooking)
        .options(
            joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
            joinedload(PNRBooking.vouchers),
        )
        .filter(
            PNRBooking.active_flight_id == flight.id,
            PNRBooking.airline_id == staff_user.airline_id,
        )
        .order_by(PNRBooking.created_at.asc())
        .all()
    )
    try:
        baggage = list_all_baggage_records(
            db,
            airline_id=staff_user.airline_id,
            flight_number=flight.flight_number,
        )
    except BaggageStoreUnavailableError:
        baggage = []

    return {
        "flight": serialize_flight(flight),
        "bookings": [
            {
                "booking_id": b.id,
                "pnr": b.pnr,
                "passenger_name": b.passenger.user.full_name,
                "passenger_email": b.passenger.user.email,
                "seat_number": b.seat_number,
                "cabin_class": b.cabin_class,
                "booking_status": b.booking_status,
                "checkin_status": b.checkin_status,
                "boarding_status": b.boarding_status,
                "recovery_status": b.recovery_status,
                "baggage_tag": b.baggage_tag,
                "voucher_count": len(b.vouchers),
            }
            for b in bookings
        ],
        "baggage": baggage,
    }


@router.post("/flights/{flight_ref}/disrupt")
async def staff_disrupt_flight(
    flight_ref: str,
    payload: FlightDisruptionRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    flight = _ensure_airline_flight(db, flight_ref, staff_user)
    try:
        updated, disruption_event, passenger_notifs = apply_flight_disruption(
            db,
            flight=flight,
            status=payload.status,
            delay_minutes=payload.delay_minutes,
            disruption_reason=payload.disruption_reason,
            estimated_departure=payload.estimated_departure,
            estimated_arrival=payload.estimated_arrival,
            gate=payload.gate,
            terminal=payload.terminal,
            available_seats_override=payload.available_seats_override,
            trigger_recovery=payload.trigger_recovery,
            actor_id=staff_user.id,
            actor_role=staff_user.role,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    data = serialize_flight(updated)
    event_type = (
        "FLIGHT_CANCELLED"
        if updated.status == "CANCELLED"
        else ("FLIGHT_DELAYED" if updated.status == "DELAYED" else "FLIGHT_STATUS_UPDATED")
    )
    await event_bus.publish(topic="flight-events", event_type=event_type, payload=data)
    for n in passenger_notifs:
        await event_bus.publish(topic="passenger-notifications", event_type="DISRUPTION_ALERT", payload=n)
        for vtype in n.get("unlocked_vouchers") or []:
            await event_bus.publish(
                topic="voucher-events",
                event_type="VOUCHER_ISSUED",
                payload={
                    "pnr": n["pnr"],
                    "airline_id": n["airline_id"],
                    "user_id": n["user_id"],
                    "voucher_type": vtype,
                    "auto_unlocked": True,
                },
            )
    return {
        **data,
        "disruption_event_id": disruption_event.id if disruption_event else None,
        "affected_notifications_sent": len(passenger_notifs),
    }


@router.get("/bookings")
@router.get("/passengers")
def staff_list_bookings(
    q: str | None = None,
    flight_number: str | None = None,
    status: str | None = None,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    bookings = (
        db.query(PNRBooking)
        .options(
            joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
            joinedload(PNRBooking.airline),
            joinedload(PNRBooking.active_flight).joinedload(Flight.airline),
            joinedload(PNRBooking.vouchers),
            joinedload(PNRBooking.rebooking_history),
            joinedload(PNRBooking.recovery_offers),
        )
        .filter(
            (PNRBooking.airline_id == staff_user.airline_id)
            | (PNRBooking.rebooking_history.any(RebookingHistory.airline_id == staff_user.airline_id))
        )
        .order_by(PNRBooking.created_at.desc())
        .all()
    )
    needle = q.strip().upper() if q else None
    fn_filter = flight_number.strip().upper() if flight_number else None
    st_filter = status.strip().upper() if status else None

    rows = []
    for b in bookings:
        if fn_filter and b.active_flight.flight_number.upper() != fn_filter:
            continue
        if st_filter and b.booking_status.upper() != st_filter:
            continue
        if needle and (
            needle not in b.pnr.upper()
            and needle not in b.passenger.user.full_name.upper()
            and needle not in b.passenger.user.email.upper()
            and needle not in b.active_flight.flight_number.upper()
            and needle not in b.baggage_tag.upper()
        ):
            continue

        elig = evaluate_voucher_eligibility(b)
        alts = search_alternative_flights(db, b, include_external=False)
        accepted_offer = next((o for o in b.recovery_offers if o.status == "ACCEPTED"), None)
        pending_offers = [o for o in b.recovery_offers if o.status == "PENDING"]
        latest_rebook = b.rebooking_history[-1] if b.rebooking_history else None
        original_flight = (
            b.rebooking_history[0].from_flight_number
            if b.rebooking_history
            else b.active_flight.flight_number
        )
        alternative_flight = (
            latest_rebook.to_flight_number
            if latest_rebook
            else (
                accepted_offer.target_flight_number
                if accepted_offer
                else (pending_offers[0].target_flight_number if pending_offers else None)
            )
        )
        if latest_rebook:
            selected_option = f"Rebooked to {latest_rebook.to_flight_number} (Seat {latest_rebook.to_seat})"
            rebooking_status = "REBOOKED"
            stage_label = "Rebooked"
        elif accepted_offer:
            selected_option = f"{accepted_offer.strategy} -> {accepted_offer.target_flight_number}"
            rebooking_status = "REBOOKING_PENDING"
            stage_label = "Offer Accepted"
        elif b.vouchers and b.booking_status == "DISRUPTED":
            selected_option = f"{len(b.vouchers)} Assistance Voucher(s)"
            rebooking_status = "PENDING"
            stage_label = "Assistance Requested"
        elif b.recovery_status == "DECLINED":
            selected_option = "Refund / Alternate Handling"
            rebooking_status = "NONE"
            stage_label = "Refund Requested"
        elif pending_offers:
            selected_option = f"{len(pending_offers)} Option(s) Offered"
            rebooking_status = "PENDING"
            stage_label = "Recovery Options Available"
        elif b.active_flight.status in {"DELAYED", "CANCELLED"} or b.booking_status == "DISRUPTED":
            selected_option = "Disruption Alert Sent"
            rebooking_status = "NONE"
            stage_label = "Notified" if b.recovery_status != "NONE" else "Affected"
        else:
            selected_option = "None Required"
            rebooking_status = "NONE"
            stage_label = "On Schedule"

        rows.append(
            {
                "booking_id": b.id,
                "pnr": b.pnr,
                "airline_id": b.airline_id,
                "airline_code": b.airline.code if b.airline else b.active_flight.airline_code,
                "passenger_name": b.passenger.user.full_name,
                "passenger_email": b.passenger.user.email,
                "passenger_phone": b.passenger.phone,
                "loyalty_tier": b.passenger.loyalty_tier,
                "origin_code": b.active_flight.origin_code,
                "destination_code": b.active_flight.destination_code,
                "original_flight": original_flight,
                "original_or_active_flight": b.active_flight.flight_number,
                "alternative_flight": alternative_flight,
                "selected_recovery_option": selected_option,
                "rebooking_status": rebooking_status,
                "recovery_stage_label": stage_label,
                "flight_status": b.active_flight.status,
                "delay_minutes": b.active_flight.delay_minutes,
                "booking_status": b.booking_status,
                "checkin_status": b.checkin_status,
                "boarding_status": b.boarding_status,
                "recovery_status": b.recovery_status,
                "seat_number": b.seat_number,
                "baggage_tag": b.baggage_tag,
                "voucher_count": len(b.vouchers),
                "voucher_eligible": elig["eligible"],
                "rebooking_count": len(b.rebooking_history),
                "alternative_flights_count": len(alts),
                "pending_offers_count": len(pending_offers),
            }
        )
    return rows


@router.patch("/bookings/{booking_ref}")
async def staff_update_booking(
    booking_ref: str,
    payload: StaffBookingUpdateRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    booking = _ensure_airline_booking(db, booking_ref, staff_user)
    if payload.checkin_status is not None:
        booking.checkin_status = payload.checkin_status
    if payload.boarding_status is not None:
        booking.boarding_status = payload.boarding_status
    if payload.booking_status is not None:
        booking.booking_status = payload.booking_status
    if payload.seat_number is not None and payload.seat_number != booking.seat_number:
        new_seat = (
            db.query(FlightSeat)
            .filter(
                FlightSeat.flight_id == booking.active_flight_id,
                FlightSeat.seat_number == payload.seat_number,
            )
            .first()
        )
        if not new_seat or not new_seat.is_available:
            raise HTTPException(
                status_code=400,
                detail=f"Seat '{payload.seat_number}' is unavailable on {booking.active_flight.flight_number}.",
            )
        old_seat = (
            db.query(FlightSeat)
            .filter(
                FlightSeat.flight_id == booking.active_flight_id,
                FlightSeat.seat_number == booking.seat_number,
            )
            .first()
        )
        if old_seat:
            old_seat.is_available = True
        new_seat.is_available = False
        booking.seat_number = new_seat.seat_number
        booking.cabin_class = new_seat.cabin_class

    db.add(
        AuditLog(
            actor_id=staff_user.id,
            actor_role="staff",
            airline_id=staff_user.airline_id,
            action="STAFF_BOOKING_MODIFIED",
            resource_type="pnr_booking",
            resource_id=booking.pnr,
            details=(
                f"checkin={booking.checkin_status}, boarding={booking.boarding_status}, "
                f"seat={booking.seat_number}, status={booking.booking_status}"
            ),
        )
    )
    create_notification(
        db,
        user_id=booking.passenger.user_id,
        airline_id=booking.airline_id,
        booking_id=booking.id,
        flight_id=booking.active_flight_id,
        audience="PASSENGER",
        notification_type="BOOKING_UPDATED",
        title=f"Booking Updated: {booking.pnr}",
        message=(
            f"Airline operations updated PNR {booking.pnr}: Seat {booking.seat_number}, "
            f"Check-in {booking.checkin_status}, Boarding {booking.boarding_status}."
        ),
    )
    db.commit()
    cache_manager.invalidate("flights:", f"ops:overview:{staff_user.airline_id}")
    await event_bus.publish(
        topic="booking-events",
        event_type="BOOKING_UPDATED",
        payload={
            "pnr": booking.pnr,
            "airline_id": booking.airline_id,
            "user_id": booking.passenger.user_id,
            "seat_number": booking.seat_number,
        },
    )
    return {"status": "updated", "pnr": booking.pnr, "seat_number": booking.seat_number}


@router.get("/disruptions")
def staff_list_disruptions(
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    events = (
        db.query(DisruptionEvent)
        .options(joinedload(DisruptionEvent.flight))
        .filter(DisruptionEvent.airline_id == staff_user.airline_id)
        .order_by(DisruptionEvent.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": e.id,
            "airline_id": e.airline_id,
            "flight_id": e.flight_id,
            "flight_number": e.flight.flight_number if e.flight else None,
            "event_type": e.event_type,
            "delay_minutes": e.delay_minutes,
            "reason": e.reason,
            "affected_bookings_count": e.affected_bookings_count,
            "recovery_triggered": e.recovery_triggered,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.get("/recovery")
def staff_list_recovery_operations(
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    offers = (
        db.query(RecoveryOffer)
        .options(
            joinedload(RecoveryOffer.booking)
            .joinedload(PNRBooking.passenger)
            .joinedload(PassengerProfile.user)
        )
        .filter(RecoveryOffer.airline_id == staff_user.airline_id)
        .order_by(RecoveryOffer.created_at.desc())
        .limit(150)
        .all()
    )
    out = []
    for o in offers:
        item = serialize_recovery_offer(o)
        item["passenger_name"] = (
            o.booking.passenger.user.full_name
            if o.booking and o.booking.passenger and o.booking.passenger.user
            else None
        )
        item["booking_recovery_status"] = o.booking.recovery_status if o.booking else None
        out.append(item)
    return out


@router.get("/baggage")
def staff_list_baggage(
    q: str | None = None,
    flight_number: str | None = None,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        return list_all_baggage_records(
            db,
            query_str=q,
            airline_id=staff_user.airline_id,
            flight_number=flight_number,
        )
    except BaggageStoreUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Cloud baggage store unavailable: {exc}",
        ) from exc


@router.post("/baggage/scan")
async def staff_scan_baggage(
    payload: BaggageScanCreateRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        res = record_baggage_scan(
            db,
            baggage_tag=payload.baggage_tag,
            stage=payload.stage,
            location=payload.location,
            airport_code=payload.airport_code,
            terminal=payload.terminal,
            timestamp=payload.timestamp,
            flight_number=payload.flight_number,
            transfer_flight_number=payload.transfer_flight_number,
            notes=payload.notes,
            scanner_id=payload.scanner_id,
            actor=staff_user,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except BaggageStoreUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Cloud baggage store unavailable: {exc}",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    await event_bus.publish(
        topic="baggage-events",
        event_type=f"BAGGAGE_{payload.stage}",
        payload={
            **res["event"],
            "user_id": res.get("user_id"),
            "airline_id": staff_user.airline_id,
        },
    )
    if res.get("notification"):
        await event_bus.publish(
            topic="passenger-notifications",
            event_type="BAGGAGE_UPDATE",
            payload=res["notification"],
        )
    return res


@router.get("/vouchers")
def staff_list_vouchers(
    q: str | None = None,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    vouchers = (
        db.query(Voucher)
        .options(joinedload(Voucher.booking), joinedload(Voucher.redemption))
        .filter(Voucher.airline_id == staff_user.airline_id)
        .order_by(Voucher.issued_at.desc())
        .all()
    )
    out = []
    search = q.strip().upper() if q else None
    for v in vouchers:
        if search and search not in v.voucher_code.upper() and (
            not v.booking or search not in v.booking.pnr.upper()
        ):
            continue
        out.append(serialize_voucher(v))
    return out


@router.post("/vouchers/issue")
async def staff_issue_voucher(
    payload: VoucherIssueRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    booking = _ensure_airline_booking(db, payload.booking_id, staff_user)
    try:
        voucher = issue_voucher_for_booking(
            db,
            booking=booking,
            voucher_type=payload.voucher_type,
            actor=staff_user,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    create_notification(
        db,
        user_id=booking.passenger.user_id,
        airline_id=booking.airline_id,
        booking_id=booking.id,
        flight_id=booking.active_flight_id,
        audience="PASSENGER",
        notification_type="VOUCHER_ISSUED",
        title=f"{voucher.voucher_type} Voucher Issued",
        message=f"Voucher {voucher.voucher_code} (₹{voucher.amount:.0f}) added to your wallet for PNR {booking.pnr}.",
    )
    db.commit()
    cache_manager.invalidate(f"ops:overview:{staff_user.airline_id}")
    data = serialize_voucher(voucher, booking.pnr)
    await event_bus.publish(
        topic="voucher-events",
        event_type="VOUCHER_ISSUED",
        payload={**data, "user_id": booking.passenger.user_id},
    )
    return data


@router.post("/vouchers/redeem")
async def staff_redeem_voucher(
    payload: VoucherRedeemRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        voucher = redeem_voucher_by_code(
            db,
            voucher_code=payload.voucher_code,
            merchant_location=payload.merchant_location,
            staff_user=staff_user,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    data = serialize_voucher(voucher)
    cache_manager.invalidate(f"ops:overview:{staff_user.airline_id}")
    await event_bus.publish(
        topic="voucher-events",
        event_type="VOUCHER_REDEEMED",
        payload={
            **data,
            "user_id": voucher.booking.passenger.user_id if voucher.booking and voucher.booking.passenger else None,
        },
    )
    return data


@router.get("/notifications")
def staff_list_notifications(
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    notes = (
        db.query(Notification)
        .filter(Notification.airline_id == staff_user.airline_id)
        .order_by(Notification.created_at.desc())
        .limit(100)
        .all()
    )
    return [serialize_notification(n) for n in notes]


@router.get("/settings")
def staff_get_airline_settings(staff_user: User = Depends(staff_only)):
    a = staff_user.airline
    return {
        "id": a.id,
        "code": a.code,
        "name": a.name,
        "alliance": a.alliance,
        "support_phone": a.support_phone,
        "support_email": a.support_email,
        "default_terminal": a.default_terminal,
        "meal_delay_threshold_min": a.meal_delay_threshold_min,
        "hotel_delay_threshold_min": a.hotel_delay_threshold_min,
        "allow_interline_rebooking": a.allow_interline_rebooking,
        "is_active": a.is_active,
    }


@router.patch("/settings")
def staff_update_airline_settings(
    payload: AirlineSettingsUpdateRequest,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    airline = staff_user.airline
    if payload.support_phone is not None:
        airline.support_phone = payload.support_phone.strip()
    if payload.support_email is not None:
        airline.support_email = str(payload.support_email)
    if payload.default_terminal is not None:
        airline.default_terminal = payload.default_terminal.strip()
    if payload.meal_delay_threshold_min is not None:
        airline.meal_delay_threshold_min = payload.meal_delay_threshold_min
    if payload.hotel_delay_threshold_min is not None:
        airline.hotel_delay_threshold_min = payload.hotel_delay_threshold_min
    if payload.allow_interline_rebooking is not None:
        airline.allow_interline_rebooking = payload.allow_interline_rebooking

    db.add(
        AuditLog(
            actor_id=staff_user.id,
            actor_role="staff",
            airline_id=airline.id,
            action="AIRLINE_SETTINGS_UPDATED",
            resource_type="airline",
            resource_id=airline.code,
            details=(
                f"meal>={airline.meal_delay_threshold_min}m, "
                f"hotel>={airline.hotel_delay_threshold_min}m, "
                f"interline={airline.allow_interline_rebooking}"
            ),
        )
    )
    db.commit()
    db.refresh(airline)
    cache_manager.invalidate("flights:", f"ops:overview:{airline.id}")
    return staff_get_airline_settings(staff_user)


@router.get("/legacy-demo")
def staff_legacy_soap_demo(
    pnr: str = "AIR204",
    staff_user: User = Depends(staff_only),
):
    """Demonstrates cached legacy lookup and live SOAP envelope diagnostics."""
    cached = legacy_soap_adapter.lookup_pnr_cached(pnr.upper())
    sample_xml = legacy_soap_adapter.build_rebook_soap_envelope(
        pnr=pnr.upper(),
        legacy_record_locator="LEGACY-RES-9021",
        from_flight=f"{staff_user.airline.code}204",
        to_flight=f"{staff_user.airline.code}509",
        seat_number="10A",
        idempotency_key=f"preview-{pnr.upper()}",
    )
    return {
        "airline_code": staff_user.airline.code,
        "lookup": cached,
        "health": legacy_soap_adapter.check_health(),
        "sample_soap_request_xml": sample_xml,
    }

"""Multi-airline booking creation, transactional rebooking, and recovery offer acceptance."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.integrations.legacy_soap_adapter import legacy_soap_adapter
from app.integrations.mongodb_store import BaggageStoreUnavailableError, mongo_store
from app.integrations.redis_cache import cache_manager
from app.models.entities import (
    Airline,
    Airport,
    AuditLog,
    BoardingPass,
    Flight,
    FlightSeat,
    PassengerProfile,
    PNRBooking,
    RebookingHistory,
    RecoveryOffer,
    User,
    Voucher,
)
from app.monitoring.metrics import metrics_recorder
from app.services.flight_service import calculate_connection_risk, serialize_flight
from app.services.recovery_service import create_notification, serialize_recovery_offer
from app.services.voucher_service import evaluate_voucher_eligibility, serialize_voucher
from sqlalchemy.orm import Session, joinedload


def serialize_boarding_pass(bp: BoardingPass, booking: PNRBooking, flight: Flight) -> dict[str, Any]:
    passenger_name = (
        booking.passenger.user.full_name
        if booking.passenger and booking.passenger.user
        else "Passenger"
    )
    return {
        "id": bp.id,
        "booking_id": bp.booking_id,
        "pnr": booking.pnr,
        "passenger_name": passenger_name,
        "airline_code": flight.airline_code,
        "airline_name": flight.airline.name if flight.airline else flight.airline_code,
        "flight_number": flight.flight_number,
        "origin_code": flight.origin_code,
        "destination_code": flight.destination_code,
        "departure_time": flight.estimated_departure.isoformat(),
        "arrival_time": flight.estimated_arrival.isoformat(),
        "terminal": flight.terminal,
        "gate": flight.gate,
        "seat_number": bp.seat_number,
        "boarding_group": bp.boarding_group,
        "boarding_time": bp.boarding_time.isoformat(),
        "qr_payload": bp.qr_payload,
        "is_active": bp.is_active,
        "issued_at": bp.issued_at.isoformat(),
        "simulation_notice": "",
    }


def serialize_booking_detail(db: Session, booking: PNRBooking) -> dict[str, Any]:
    active_bp = (
        db.query(BoardingPass)
        .filter(BoardingPass.booking_id == booking.id, BoardingPass.is_active.is_(True))
        .order_by(BoardingPass.issued_at.desc())
        .first()
    )
    rebookings = (
        db.query(RebookingHistory)
        .filter(RebookingHistory.booking_id == booking.id)
        .order_by(RebookingHistory.created_at.desc())
        .all()
    )
    vouchers = (
        db.query(Voucher)
        .filter(Voucher.booking_id == booking.id)
        .order_by(Voucher.issued_at.desc())
        .all()
    )
    offers = (
        db.query(RecoveryOffer)
        .filter(RecoveryOffer.booking_id == booking.id)
        .order_by(RecoveryOffer.created_at.desc())
        .all()
    )
    eligibility = evaluate_voucher_eligibility(booking)
    conn_risk = calculate_connection_risk(booking)
    airline = booking.airline or booking.active_flight.airline

    bag_status = "NOT_RECEIVED"
    bag_location = f"Awaiting drop-off at {booking.active_flight.origin_code}"
    try:
        bag_events = mongo_store.get_events_by_tag(booking.baggage_tag)
        if bag_events:
            latest_bag = bag_events[-1]
            bag_status = str(latest_bag.get("stage") or "NOT_RECEIVED")
            bag_location = str(latest_bag.get("location") or bag_location)
    except BaggageStoreUnavailableError:
        bag_status = "NOT_RECEIVED"

    return {
        "id": booking.id,
        "pnr": booking.pnr,
        "airline_id": booking.airline_id,
        "airline_code": airline.code if airline else booking.active_flight.airline_code,
        "airline_name": airline.name if airline else booking.active_flight.airline_code,
        "passenger_name": booking.passenger.user.full_name,
        "passenger_email": booking.passenger.user.email,
        "passenger_phone": booking.passenger.phone,
        "loyalty_tier": booking.passenger.loyalty_tier,
        "seat_number": booking.seat_number,
        "cabin_class": booking.cabin_class,
        "booking_status": booking.booking_status,
        "checkin_status": booking.checkin_status,
        "boarding_status": booking.boarding_status,
        "recovery_status": booking.recovery_status,
        "baggage_tag": booking.baggage_tag,
        "baggage_status": bag_status,
        "baggage_location": bag_location,
        "legacy_record_locator": booking.legacy_record_locator,
        "fare_paid": booking.fare_paid,
        "booked_flight_source": getattr(booking, "booked_flight_source", None) or "STAFF_CREATED",
        "booked_fare_source": getattr(booking, "booked_fare_source", None) or "SIMULATED_FARE",
        "active_flight": serialize_flight(booking.active_flight),
        "connecting_flight": serialize_flight(booking.connecting_flight)
        if booking.connecting_flight
        else None,
        "boarding_pass": serialize_boarding_pass(active_bp, booking, booking.active_flight)
        if active_bp
        else None,
        "vouchers": [serialize_voucher(v, booking.pnr) for v in vouchers],
        "rebooking_history": [
            {
                "id": r.id,
                "booking_id": r.booking_id,
                "from_flight_number": r.from_flight_number,
                "to_flight_number": r.to_flight_number,
                "from_seat": r.from_seat,
                "to_seat": r.to_seat,
                "fare_difference": r.fare_difference,
                "reason": r.reason,
                "initiated_by": r.initiated_by,
                "legacy_sync_status": r.legacy_sync_status,
                "legacy_confirmation_code": r.legacy_confirmation_code,
                "created_at": r.created_at.isoformat(),
            }
            for r in rebookings
        ],
        "recovery_offers": [serialize_recovery_offer(o, booking.pnr) for o in offers],
        "voucher_eligibility": eligibility,
        "connection_risk": conn_risk,
    }


def _booking_query(db: Session):
    return db.query(PNRBooking).options(
        joinedload(PNRBooking.airline),
        joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
        joinedload(PNRBooking.active_flight).joinedload(Flight.airline),
        joinedload(PNRBooking.active_flight).joinedload(Flight.origin),
        joinedload(PNRBooking.active_flight).joinedload(Flight.destination),
        joinedload(PNRBooking.connecting_flight).joinedload(Flight.airline),
        joinedload(PNRBooking.connecting_flight).joinedload(Flight.origin),
        joinedload(PNRBooking.connecting_flight).joinedload(Flight.destination),
    )


def get_bookings_for_user(db: Session, user: User) -> list[PNRBooking]:
    if user.role == "staff":
        q = _booking_query(db)
        if user.airline_id:
            q = q.filter(PNRBooking.airline_id == user.airline_id)
        return q.order_by(PNRBooking.created_at.asc()).all()

    profile = db.query(PassengerProfile).filter(PassengerProfile.user_id == user.id).first()
    if not profile:
        return []
    return (
        _booking_query(db)
        .filter(PNRBooking.passenger_id == profile.id)
        .order_by(PNRBooking.created_at.desc())
        .all()
    )


def get_authorized_booking(db: Session, user: User, booking_ref: str) -> PNRBooking:
    booking = (
        _booking_query(db)
        .filter((PNRBooking.id == booking_ref) | (PNRBooking.pnr == booking_ref.upper()))
        .first()
    )
    if not booking:
        raise ValueError(f"Booking '{booking_ref}' not found.")
    if user.role == "staff":
        if not user.airline_id or booking.airline_id != user.airline_id:
            raise PermissionError("Not authorized to access another airline's booking.")
        return booking
    if booking.passenger.user_id != user.id:
        raise PermissionError("Not authorized to access this PNR booking.")
    return booking


def _materialize_oag_flight(db: Session, offer: dict[str, Any]) -> Flight:
    """Persist an OAG live offer into relational Flight + FlightSeat rows for atomic booking."""
    fn = str(offer["flight_number"]).upper()
    existing = (
        db.query(Flight)
        .options(
            joinedload(Flight.airline),
            joinedload(Flight.origin),
            joinedload(Flight.destination),
        )
        .filter(Flight.flight_number == fn)
        .first()
    )
    if existing:
        active_bookings = (
            db.query(PNRBooking).filter(PNRBooking.active_flight_id == existing.id).count()
        )
        if active_bookings == 0 and existing.status == "ON_TIME":
            try:
                dep_oag = datetime.fromisoformat(str(offer["scheduled_departure"]))
                arr_oag = datetime.fromisoformat(str(offer["scheduled_arrival"]))
                if arr_oag > dep_oag:
                    existing.scheduled_departure = dep_oag
                    existing.scheduled_arrival = arr_oag
                    existing.estimated_departure = dep_oag
                    existing.estimated_arrival = arr_oag
                existing.data_source = str(offer.get("data_source") or "OAG_FLIGHT_INFO")
                if offer.get("terminal"):
                    existing.terminal = str(offer["terminal"])[:16]
                db.flush()
            except ValueError:
                db.flush()
        return existing

    airline_code = str(offer.get("airline_code") or fn[:2] or "AI").upper()[:8]
    airline = db.query(Airline).filter(Airline.code == airline_code).first()
    if not airline:
        airline = Airline(
            code=airline_code,
            name=str(offer.get("airline_name") or airline_code),
        )
        db.add(airline)
        db.flush()

    for code in (offer["origin_code"], offer["destination_code"]):
        c = str(code).upper()[:8]
        if not db.query(Airport).filter(Airport.code == c).first():
            db.add(Airport(code=c, name=f"{c} International Airport", city=c, country="Unknown"))
            db.flush()

    dep = datetime.fromisoformat(str(offer["scheduled_departure"]))
    arr = datetime.fromisoformat(str(offer["scheduled_arrival"]))
    seat_numbers = offer.get("available_seat_numbers") or [
        "10A", "10C", "11A", "11C", "12A", "12C", "14A", "14C", "15A", "15C", "16A", "16C"
    ]

    flight = Flight(
        flight_number=fn,
        airline_code=airline.code,
        airline_id=airline.id,
        origin_code=str(offer["origin_code"]).upper(),
        destination_code=str(offer["destination_code"]).upper(),
        scheduled_departure=dep,
        scheduled_arrival=arr,
        estimated_departure=dep,
        estimated_arrival=arr,
        status="ON_TIME",
        boarding_status="NOT_STARTED",
        delay_minutes=0,
        terminal=str(offer.get("terminal") or "Not set")[:16],
        gate=str(offer.get("gate") or "TBD")[:16],
        aircraft_type=str(offer.get("aircraft_type") or "Commercial Jet")[:48],
        stops=int(offer.get("stops") or 0),
        base_fare=float(offer.get("base_fare") or 175.0),
        total_seats=len(seat_numbers),
        available_seats=len(seat_numbers),
        data_source=str(offer.get("data_source") or "OAG_FLIGHT_INFO"),
    )
    db.add(flight)
    db.flush()
    for sn in seat_numbers:
        pos = "Window" if sn.endswith(("A", "F")) else ("Aisle" if sn.endswith(("C", "D")) else "Middle")
        db.add(
            FlightSeat(
                flight_id=flight.id,
                seat_number=sn,
                cabin_class="Economy",
                seat_position=pos,
                is_available=True,
            )
        )
    db.flush()
    return flight


def execute_atomic_rebooking(
    db: Session,
    *,
    booking: PNRBooking,
    target_flight_ref: str,
    requested_seat: str | None,
    reason: str,
    actor: User,
    initiated_by: str = "passenger",
) -> dict[str, Any]:
    """Atomically move booking to target flight, prevent duplicate seats, sync SOAP & baggage."""
    target_flight = (
        db.query(Flight)
        .options(
            joinedload(Flight.airline),
            joinedload(Flight.origin),
            joinedload(Flight.destination),
        )
        .filter((Flight.id == target_flight_ref) | (Flight.flight_number == target_flight_ref.upper()))
        .first()
    )
    if not target_flight and target_flight_ref.startswith("oag:"):
        offer = cache_manager.get_json(f"oag:offer:{target_flight_ref}")
        if offer:
            target_flight = _materialize_oag_flight(db, offer)

    if not target_flight:
        metrics_recorder.record_rebooking(False)
        raise ValueError(f"Target flight '{target_flight_ref}' not found.")
    if (
        initiated_by == "passenger"
        and booking.active_flight.status not in {"DELAYED", "CANCELLED"}
        and booking.booking_status != "DISRUPTED"
    ):
        metrics_recorder.record_rebooking(False)
        raise ValueError(
            "Self-service recovery rebooking is available only when your flight is delayed or cancelled."
        )
    if target_flight.id == booking.active_flight_id:
        metrics_recorder.record_rebooking(False)
        raise ValueError("Booking is already assigned to this flight.")
    if target_flight.status == "CANCELLED":
        metrics_recorder.record_rebooking(False)
        raise ValueError(f"Cannot rebook onto cancelled flight {target_flight.flight_number}.")

    airline = booking.airline or booking.active_flight.airline
    if airline and not airline.allow_interline_rebooking:
        if target_flight.airline_id != booking.airline_id:
            metrics_recorder.record_rebooking(False)
            raise ValueError(
                f"{airline.name} policy allows same-carrier rebooking only."
            )

    try:
        seat_query = db.query(FlightSeat).filter(
            FlightSeat.flight_id == target_flight.id,
            FlightSeat.is_available.is_(True),
        )
        if requested_seat:
            seat_query = seat_query.filter(FlightSeat.seat_number == requested_seat.upper())
        target_seat = seat_query.with_for_update().order_by(FlightSeat.seat_number.asc()).first()

        if not target_seat:
            raise ValueError(
                f"Requested seat '{requested_seat}' is unavailable on {target_flight.flight_number}."
                if requested_seat
                else f"No seats remaining on {target_flight.flight_number}."
            )

        existing_holder = (
            db.query(PNRBooking)
            .filter(
                PNRBooking.active_flight_id == target_flight.id,
                PNRBooking.seat_number == target_seat.seat_number,
                PNRBooking.id != booking.id,
            )
            .first()
        )
        if existing_holder:
            raise ValueError(
                f"Seat {target_seat.seat_number} on {target_flight.flight_number} is already assigned."
            )

        old_flight = booking.active_flight
        old_seat_number = booking.seat_number
        old_airline_id = booking.airline_id

        old_seat = (
            db.query(FlightSeat)
            .filter(
                FlightSeat.flight_id == old_flight.id,
                FlightSeat.seat_number == old_seat_number,
            )
            .first()
        )
        if old_seat and not old_seat.is_available:
            old_seat.is_available = True
            old_flight.available_seats = min(old_flight.total_seats, old_flight.available_seats + 1)

        target_seat.is_available = False
        target_flight.available_seats = max(0, target_flight.available_seats - 1)

        soap_result = legacy_soap_adapter.sync_rebooking(
            pnr=booking.pnr,
            legacy_record_locator=booking.legacy_record_locator,
            from_flight=old_flight.flight_number,
            to_flight=target_flight.flight_number,
            seat_number=target_seat.seat_number,
        )
        if soap_result["status"] != "CONFIRMED":
            raise RuntimeError(
                f"Legacy SOAP reservation rejected rebooking: {soap_result.get('message')}"
            )

        for old_bp in (
            db.query(BoardingPass)
            .filter(BoardingPass.booking_id == booking.id, BoardingPass.is_active.is_(True))
            .all()
        ):
            old_bp.is_active = False

        booking.active_flight_id = target_flight.id
        booking.airline_id = target_flight.airline_id
        booking.seat_number = target_seat.seat_number
        booking.cabin_class = target_seat.cabin_class
        booking.booking_status = "REBOOKED"
        booking.recovery_status = "REBOOKED"

        # Mark matching recovery offers as ACCEPTED and expire others
        pending_offers = (
            db.query(RecoveryOffer)
            .filter(RecoveryOffer.booking_id == booking.id, RecoveryOffer.status == "PENDING")
            .all()
        )
        now_utc = datetime.now(timezone.utc)
        for off in pending_offers:
            if off.target_flight_number == target_flight.flight_number:
                off.status = "ACCEPTED"
                off.responded_at = now_utc
            else:
                off.status = "EXPIRED"
                off.responded_at = now_utc

        fare_diff = (
            0.0
            if target_flight.airline_code == old_flight.airline_code
            else round(max(0.0, target_flight.base_fare - booking.fare_paid), 2)
        )

        qr_payload = json.dumps(
            {
                "system": "AIRSYNC_AI_SIM",
                "type": "BOARDING_PASS",
                "pnr": booking.pnr,
                "flight": target_flight.flight_number,
                "seat": target_seat.seat_number,
                "passenger": booking.passenger.user.full_name,
                "legacy_conf": soap_result["confirmation_code"],
            },
            separators=(",", ":"),
        )
        db.add(
            BoardingPass(
                booking_id=booking.id,
                flight_id=target_flight.id,
                seat_number=target_seat.seat_number,
                boarding_group="Group A"
                if booking.passenger.loyalty_tier in {"Gold", "Platinum"}
                else "Group B",
                boarding_time=target_flight.estimated_departure - timedelta(minutes=40),
                qr_payload=qr_payload,
                is_active=True,
            )
        )
        db.add(
            RebookingHistory(
                booking_id=booking.id,
                airline_id=old_airline_id,
                from_flight_number=old_flight.flight_number,
                to_flight_number=target_flight.flight_number,
                from_seat=old_seat_number,
                to_seat=target_seat.seat_number,
                fare_difference=fare_diff,
                reason=reason,
                initiated_by=initiated_by,
                legacy_sync_status="SYNCED",
                legacy_confirmation_code=soap_result["confirmation_code"],
            )
        )
        db.add(
            AuditLog(
                actor_id=actor.id,
                actor_role=actor.role,
                airline_id=target_flight.airline_id,
                action="BOOKING_REBOOKED",
                resource_type="pnr_booking",
                resource_id=booking.pnr,
                details=(
                    f"{old_flight.flight_number}({old_seat_number}) -> "
                    f"{target_flight.flight_number}({target_seat.seat_number}) "
                    f"legacy_conf={soap_result['confirmation_code']}"
                ),
            )
        )
        create_notification(
            db,
            user_id=booking.passenger.user_id,
            airline_id=target_flight.airline_id,
            booking_id=booking.id,
            flight_id=target_flight.id,
            audience="PASSENGER",
            notification_type="REBOOKING_CONFIRMED",
            title=f"Rebooking Confirmed: {target_flight.flight_number}",
            message=(
                f"PNR {booking.pnr} rebooked from {old_flight.flight_number} to "
                f"{target_flight.flight_number} (Seat {target_seat.seat_number}). "
                f"Updated boarding pass issued."
            ),
        )
        create_notification(
            db,
            airline_id=old_airline_id,
            booking_id=booking.id,
            flight_id=target_flight.id,
            audience="AIRLINE_STAFF",
            notification_type="PASSENGER_REBOOKED",
            title=f"PNR {booking.pnr} Rebooked",
            message=f"{booking.passenger.user.full_name} moved {old_flight.flight_number} -> {target_flight.flight_number}.",
        )

        db.commit()
        db.refresh(booking)
        cache_manager.invalidate("flights:", "ops:overview")
        metrics_recorder.record_rebooking(True)

        # Update baggage transfer routing in MongoDB Atlas automatically when baggage exists
        try:
            existing_bag_events = mongo_store.get_events_by_tag(booking.baggage_tag)
            if existing_bag_events:
                mongo_store.insert_scan_event(
                    baggage_tag=booking.baggage_tag,
                    pnr=booking.pnr,
                    airline_id=target_flight.airline_id,
                    airline_code=target_flight.airline_code,
                    flight_number=old_flight.flight_number,
                    transfer_flight_number=target_flight.flight_number,
                    stage="TRANSFER",
                    location=f"{target_flight.origin_code} Transfer Sortation -> {target_flight.terminal} Gate {target_flight.gate}",
                    scanner_id=f"{target_flight.origin_code}-AUTO-XFER",
                    notes=f"Simulated auto-reroute from {old_flight.flight_number} onto {target_flight.flight_number}",
                    is_simulated=True,
                )
        except BaggageStoreUnavailableError:
            pass

        return {
            "booking": serialize_booking_detail(db, booking),
            "legacy_sync": soap_result,
            "from_flight": old_flight.flight_number,
            "to_flight": target_flight.flight_number,
            "seat_number": target_seat.seat_number,
            "airline_id": target_flight.airline_id,
            "user_id": booking.passenger.user_id,
        }
    except Exception:
        db.rollback()
        metrics_recorder.record_rebooking(False)
        raise


def create_booking_for_passenger(
    db: Session,
    *,
    user: User,
    flight_ref: str,
    connecting_flight_ref: str | None = None,
    requested_seat: str | None = None,
    check_in_baggage: bool = True,
) -> dict[str, Any]:
    """Create a live PNR booking, boarding pass, and initial MongoDB Atlas baggage scans."""
    profile = db.query(PassengerProfile).filter(PassengerProfile.user_id == user.id).first()
    if not profile:
        profile = PassengerProfile(
            user_id=user.id,
            loyalty_tier="Silver",
            frequent_flyer_number=f"AI-FF-{uuid.uuid4().hex[:6].upper()}",
        )
        db.add(profile)
        db.flush()

    flight = (
        db.query(Flight)
        .options(
            joinedload(Flight.airline),
            joinedload(Flight.origin),
            joinedload(Flight.destination),
        )
        .filter((Flight.id == flight_ref) | (Flight.flight_number == flight_ref.upper()))
        .first()
    )
    if not flight and flight_ref.startswith("oag:"):
        offer = cache_manager.get_json(f"oag:offer:{flight_ref}")
        if offer:
            flight = _materialize_oag_flight(db, offer)
    if not flight:
        raise ValueError(f"Flight '{flight_ref}' not found.")
    if flight.status == "CANCELLED":
        raise ValueError(f"Flight {flight.flight_number} is cancelled.")

    conn_flight = None
    if connecting_flight_ref:
        conn_flight = (
            db.query(Flight)
            .filter(
                (Flight.id == connecting_flight_ref)
                | (Flight.flight_number == connecting_flight_ref.upper())
            )
            .first()
        )

    seat_q = db.query(FlightSeat).filter(
        FlightSeat.flight_id == flight.id,
        FlightSeat.is_available.is_(True),
    )
    if requested_seat:
        seat_q = seat_q.filter(FlightSeat.seat_number == requested_seat.upper())
    seat = seat_q.with_for_update().order_by(FlightSeat.seat_number.asc()).first()
    if not seat:
        raise ValueError(
            f"Requested seat '{requested_seat}' is unavailable on {flight.flight_number}."
            if requested_seat
            else f"No available seats on {flight.flight_number}."
        )

    seat.is_available = False
    flight.available_seats = max(0, flight.available_seats - 1)

    pnr = f"AS{uuid.uuid4().hex[:4].upper()}"
    bag_tag = f"AS{uuid.uuid4().int % 10**10:010d}"
    locator = f"LEGACY-RES-{uuid.uuid4().hex[:4].upper()}"
    booking_status = "DISRUPTED" if flight.status in {"DELAYED", "CANCELLED"} else "CONFIRMED"

    flight_source = (
        "OAG_LIVE"
        if str(getattr(flight, "data_source", "") or "").startswith("OAG")
        else "STAFF_CREATED"
    )
    booking = PNRBooking(
        pnr=pnr,
        airline_id=flight.airline_id,
        passenger_id=profile.id,
        active_flight_id=flight.id,
        connecting_flight_id=conn_flight.id if conn_flight else None,
        seat_number=seat.seat_number,
        cabin_class=seat.cabin_class,
        booking_status=booking_status,
        checkin_status="NOT_CHECKED_IN",
        boarding_status="NOT_BOARDED",
        recovery_status="NONE",
        baggage_tag=bag_tag,
        legacy_record_locator=locator,
        fare_paid=flight.base_fare,
        booked_flight_source=flight_source,
        booked_fare_source="SIMULATED_FARE",
    )
    db.add(booking)
    db.flush()

    qr_payload = json.dumps(
        {
            "system": "AIRSYNC_AI_SIM",
            "type": "BOARDING_PASS",
            "pnr": pnr,
            "flight": flight.flight_number,
            "seat": seat.seat_number,
            "passenger": user.full_name,
        },
        separators=(",", ":"),
    )
    db.add(
        BoardingPass(
            booking_id=booking.id,
            flight_id=flight.id,
            seat_number=seat.seat_number,
            boarding_group="Group B",
            boarding_time=flight.estimated_departure - timedelta(minutes=40),
            qr_payload=qr_payload,
            is_active=True,
        )
    )
    db.add(
        AuditLog(
            actor_id=user.id,
            actor_role=user.role,
            airline_id=flight.airline_id,
            action="BOOKING_CREATED",
            resource_type="pnr_booking",
            resource_id=pnr,
            details=f"flight={flight.flight_number}, seat={seat.seat_number}, bag={bag_tag}",
        )
    )
    create_notification(
        db,
        user_id=user.id,
        airline_id=flight.airline_id,
        booking_id=booking.id,
        flight_id=flight.id,
        audience="PASSENGER",
        notification_type="BOOKING_CONFIRMED",
        title=f"Booking Confirmed: {flight.flight_number}",
        message=f"Simulated demo booking PNR {pnr} confirmed on {flight.airline.name} {flight.flight_number} (Seat {seat.seat_number}).",
    )
    db.commit()
    db.refresh(booking)
    cache_manager.invalidate("flights:", "ops:overview")

    if check_in_baggage:
        try:
            mongo_store.insert_scan_event(
                baggage_tag=bag_tag,
                pnr=pnr,
                airline_id=flight.airline_id,
                airline_code=flight.airline_code,
                flight_number=flight.flight_number,
                stage="NOT_RECEIVED",
                location=f"Awaiting drop-off at {flight.origin_code}",
                scanner_id=f"{flight.origin_code}-BOOKING-INIT",
                notes="Booking confirmed — baggage not yet received at airport drop-off",
                timestamp=datetime.now(timezone.utc).isoformat(),
                is_simulated=True,
            )
        except BaggageStoreUnavailableError:
            pass

    hydrated = get_authorized_booking(db, user, booking.id)
    return serialize_booking_detail(db, hydrated)


def respond_to_recovery_offer(
    db: Session,
    *,
    offer_id: str,
    decision: str,
    user: User,
    seat_number: str | None = None,
) -> dict[str, Any]:
    offer = (
        db.query(RecoveryOffer)
        .options(joinedload(RecoveryOffer.booking))
        .filter(RecoveryOffer.id == offer_id)
        .first()
    )
    if not offer:
        raise ValueError("Recovery offer not found.")
    booking = get_authorized_booking(db, user, offer.booking_id)
    if offer.status != "PENDING":
        raise ValueError(f"Recovery offer is already {offer.status}.")

    if decision == "DECLINE":
        offer.status = "DECLINED"
        offer.responded_at = datetime.now(timezone.utc)
        remaining = (
            db.query(RecoveryOffer)
            .filter(RecoveryOffer.booking_id == booking.id, RecoveryOffer.status == "PENDING")
            .count()
        )
        if remaining == 0:
            booking.recovery_status = "DECLINED"
        db.commit()
        return {"decision": "DECLINED", "booking": serialize_booking_detail(db, booking)}

    # ACCEPT -> validate and execute atomic rebooking
    res = execute_atomic_rebooking(
        db,
        booking=booking,
        target_flight_ref=offer.target_flight_ref,
        requested_seat=seat_number,
        reason=f"Passenger accepted {offer.strategy} recovery offer ({offer.target_flight_number})",
        actor=user,
        initiated_by="passenger",
    )
    return {"decision": "ACCEPTED", **res}

"""Multi-airline flight operations, search, disruption recovery triggers, and KPIs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.integrations.mongodb_store import BaggageStoreUnavailableError, mongo_store
from app.integrations.oag_client import oag_client
from app.integrations.redis_cache import cache_manager
from app.models.entities import (
    Airline,
    Airport,
    AuditLog,
    DisruptionEvent,
    Flight,
    FlightSeat,
    Notification,
    PassengerProfile,
    PNRBooking,
    RebookingHistory,
    Voucher,
)
from app.services.recovery_service import (
    create_notification,
    generate_recovery_offers_for_booking,
)
from app.services.voucher_service import auto_unlock_disruption_vouchers
from sqlalchemy.orm import Session, joinedload

SUPPORTED_SEARCH_AIRLINES: dict[str, str] = {
    "AI": "Air India",
    "6E": "IndiGo",
    "QP": "Akasa Air",
    "SG": "SpiceJet",
}


def _to_local_date_str(dt: datetime, tz_name: str | None) -> str:
    aware = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    try:
        tz = ZoneInfo(tz_name or "Asia/Kolkata")
    except Exception:
        tz = timezone.utc
    return aware.astimezone(tz).strftime("%Y-%m-%d")


def serialize_flight(flight: Flight) -> dict[str, Any]:
    ds = getattr(flight, "data_source", None) or "SYNTHETIC_DB"
    is_oag = str(ds).startswith("OAG")
    dep = flight.estimated_departure
    arr = flight.estimated_arrival
    dur_min = max(30, int((arr - dep).total_seconds() // 60)) if dep and arr else None
    return {
        "id": flight.id,
        "flight_number": flight.flight_number,
        "airline_id": flight.airline_id,
        "airline_code": flight.airline_code,
        "airline_name": flight.airline.name if flight.airline else flight.airline_code,
        "origin_code": flight.origin_code,
        "origin_city": flight.origin.city if flight.origin else flight.origin_code,
        "destination_code": flight.destination_code,
        "destination_city": flight.destination.city
        if flight.destination
        else flight.destination_code,
        "scheduled_departure": flight.scheduled_departure.isoformat(),
        "scheduled_arrival": flight.scheduled_arrival.isoformat(),
        "estimated_departure": flight.estimated_departure.isoformat(),
        "estimated_arrival": flight.estimated_arrival.isoformat(),
        "status": flight.status,
        "boarding_status": flight.boarding_status,
        "delay_minutes": flight.delay_minutes,
        "disruption_reason": flight.disruption_reason,
        "terminal": flight.terminal,
        "gate": flight.gate,
        "aircraft_type": flight.aircraft_type,
        "stops": flight.stops,
        "base_fare": flight.base_fare,
        "total_seats": flight.total_seats,
        "available_seats": flight.available_seats,
        "duration_minutes": dur_min,
        "data_source": ds,
        "source_type": "OAG_LIVE" if is_oag else "STAFF_CREATED",
        "source_label": "OAG Live Schedule" if is_oag else "Staff Created Simulation",
        "fare_source": "SIMULATED_FARE",
        "fare_source_label": "Simulated Fare",
        "is_live_external": is_oag,
    }


def unified_flight_search(
    db: Session,
    *,
    origin: str | None = None,
    destination: str | None = None,
    date_str: str | None = None,
    airline_code: str | None = None,
    passengers: int = 1,
    include_oag: bool = True,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """Merge OAG live schedules and staff-created DB flights, filtered to 4 carriers and deduplicated."""
    orig = origin.strip().upper() if origin else None
    dest = destination.strip().upper() if destination else None
    carrier = airline_code.strip().upper() if airline_code else None
    target_date = date_str.strip()[:10] if date_str and date_str.strip() else None
    pax_req = max(1, int(passengers or 1))

    if carrier and carrier not in SUPPORTED_SEARCH_AIRLINES:
        return {
            "flights": [],
            "total_count": 0,
            "oag_count": 0,
            "staff_count": 0,
            "page": page,
            "page_size": page_size,
            "oag_status": "skipped",
            "oag_error": None,
            "bookable_flights": [],
            "oag_external_schedules": [],
            "inventory_notice": "Only IndiGo, Air India, Akasa Air, and SpiceJet are included in passenger search.",
        }

    # 1. Query DB flights (staff-created simulated flights + synced OAG flights)
    q = (
        db.query(Flight)
        .options(
            joinedload(Flight.airline),
            joinedload(Flight.origin),
            joinedload(Flight.destination),
        )
        .filter(
            Flight.status != "CANCELLED",
            Flight.available_seats >= pax_req,
            Flight.airline_code.in_(list(SUPPORTED_SEARCH_AIRLINES.keys())),
        )
    )
    if orig:
        q = q.filter(Flight.origin_code == orig)
    if dest:
        q = q.filter(Flight.destination_code == dest)
    if carrier:
        q = q.filter(Flight.airline_code == carrier)

    db_rows = q.order_by(Flight.scheduled_departure.asc()).all()
    if target_date:
        db_rows = [
            f
            for f in db_rows
            if _to_local_date_str(
                f.scheduled_departure, f.origin.timezone_name if f.origin else "Asia/Kolkata"
            )
            == target_date
        ]

    airport_map = {a.code: a for a in db.query(Airport).all()}
    merged_by_key: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    for f in db_rows:
        item = serialize_flight(f)
        tz_name = f.origin.timezone_name if f.origin else "Asia/Kolkata"
        local_day = target_date or _to_local_date_str(f.scheduled_departure, tz_name)
        dedup_key = (
            f.flight_number.upper(),
            f.origin_code.upper(),
            f.destination_code.upper(),
            local_day,
        )
        merged_by_key[dedup_key] = item

    # 2. Fetch live OAG flight schedules for route + date when route is selected
    oag_status = "disabled"
    oag_error: str | None = None
    if include_oag and orig and dest:
        raw_oag, oag_status, oag_error = oag_client.get_flight_instances_with_status(
            origin_code=orig,
            destination_code=dest,
            departure_date=target_date,
            carrier_code=carrier,
            limit=10,
        )
        for oag_item in raw_oag:
            ac = str(oag_item.get("airline_code") or "").upper()
            if ac not in SUPPORTED_SEARCH_AIRLINES:
                continue
            if carrier and ac != carrier:
                continue

            fn = str(oag_item["flight_number"]).upper()
            o_orig = str(oag_item["origin_code"]).upper()
            o_dest = str(oag_item["destination_code"]).upper()
            o_day = target_date or str(oag_item["scheduled_departure"])[:10]
            dedup_key = (fn, o_orig, o_dest, o_day)
            if dedup_key in merged_by_key:
                # Existing DB record already holds authoritative seat/status state; preserve OAG source if OAG-backed
                continue

            ap_orig = airport_map.get(o_orig)
            ap_dest = airport_map.get(o_dest)
            existing_fn_match = db.query(Flight).filter(Flight.flight_number == fn).first()
            open_seats_val = (
                existing_fn_match.available_seats
                if existing_fn_match is not None
                else int(oag_item.get("available_seats") or 16)
            )
            total_seats_val = (
                existing_fn_match.total_seats
                if existing_fn_match is not None
                else int(oag_item.get("total_seats") or 16)
            )
            if open_seats_val < pax_req:
                continue
            normalized = {
                **oag_item,
                "airline_name": SUPPORTED_SEARCH_AIRLINES[ac],
                "origin_city": ap_orig.city if ap_orig else oag_item.get("origin_city", o_orig),
                "destination_city": ap_dest.city
                if ap_dest
                else oag_item.get("destination_city", o_dest),
                "available_seats": open_seats_val,
                "total_seats": total_seats_val,
                "source_type": "OAG_LIVE",
                "source_label": "OAG Live Schedule",
                "fare_source": "SIMULATED_FARE",
                "fare_source_label": "Simulated Fare",
                "is_live_external": True,
            }
            merged_by_key[dedup_key] = normalized

    all_flights = list(merged_by_key.values())
    all_flights.sort(key=lambda x: str(x.get("estimated_departure") or x.get("scheduled_departure") or ""))

    total_count = len(all_flights)
    oag_count = sum(1 for item in all_flights if item.get("source_type") == "OAG_LIVE")
    staff_count = total_count - oag_count

    safe_page = max(1, page)
    safe_size = min(max(1, page_size), 50)
    start = (safe_page - 1) * safe_size
    paged = all_flights[start : start + safe_size]

    return {
        "flights": paged,
        "total_count": total_count,
        "oag_count": oag_count,
        "staff_count": staff_count,
        "page": safe_page,
        "page_size": safe_size,
        "oag_status": oag_status,
        "oag_error": oag_error,
        "bookable_flights": paged,
        "oag_external_schedules": [],
        "inventory_notice": (
            "Unified results merge live OAG schedules and staff-created simulated flights across "
            "IndiGo, Air India, Akasa Air, and SpiceJet using simulated booking inventory & fares."
        ),
    }


def list_flights(
    db: Session,
    origin: str | None = None,
    destination: str | None = None,
    airline_code: str | None = None,
    airline_id: str | None = None,
    date_str: str | None = None,
) -> list[dict[str, Any]]:
    cache_key = (
        f"flights:list:{airline_id or 'ALL'}:{airline_code or 'ALL'}:"
        f"{origin or 'ALL'}:{destination or 'ALL'}:{date_str or 'ALL'}"
    )
    cached = cache_manager.get_json(cache_key)
    if cached is not None:
        return cached

    query = db.query(Flight).options(
        joinedload(Flight.airline),
        joinedload(Flight.origin),
        joinedload(Flight.destination),
    )
    if airline_id:
        query = query.filter(Flight.airline_id == airline_id)
    if airline_code:
        query = query.filter(Flight.airline_code == airline_code.upper())
    if origin:
        query = query.filter(Flight.origin_code == origin.upper())
    if destination:
        query = query.filter(Flight.destination_code == destination.upper())
    flights = query.order_by(Flight.scheduled_departure.asc()).all()
    if date_str:
        target_date = date_str.strip()[:10]
        flights = [
            f
            for f in flights
            if _to_local_date_str(
                f.scheduled_departure, f.origin.timezone_name if f.origin else "Asia/Kolkata"
            )
            == target_date
        ]
    data = [serialize_flight(f) for f in flights]
    cache_manager.set_json(cache_key, data, ttl_seconds=20)
    return data


def get_flight_by_id_or_number(db: Session, flight_ref: str) -> Flight | None:
    return (
        db.query(Flight)
        .options(
            joinedload(Flight.airline),
            joinedload(Flight.origin),
            joinedload(Flight.destination),
        )
        .filter((Flight.id == flight_ref) | (Flight.flight_number == flight_ref.upper()))
        .first()
    )


def get_available_seats_for_flight(db: Session, flight_id: str) -> list[dict[str, Any]]:
    seats = (
        db.query(FlightSeat)
        .filter(FlightSeat.flight_id == flight_id)
        .order_by(FlightSeat.seat_number.asc())
        .all()
    )
    return [
        {
            "id": s.id,
            "seat_number": s.seat_number,
            "cabin_class": s.cabin_class,
            "seat_position": s.seat_position,
            "is_available": s.is_available,
        }
        for s in seats
    ]


def search_alternative_flights(
    db: Session, booking: PNRBooking, include_external: bool = True
) -> list[dict[str, Any]]:
    current_flight = booking.active_flight
    airline = booking.airline or current_flight.airline
    allow_interline = airline.allow_interline_rebooking if airline else True

    query = (
        db.query(Flight)
        .options(
            joinedload(Flight.airline),
            joinedload(Flight.origin),
            joinedload(Flight.destination),
        )
        .filter(
            Flight.origin_code == current_flight.origin_code,
            Flight.destination_code == current_flight.destination_code,
            Flight.id != current_flight.id,
            Flight.status != "CANCELLED",
            Flight.available_seats > 0,
        )
    )
    if not allow_interline:
        query = query.filter(Flight.airline_id == current_flight.airline_id)

    candidates = query.order_by(Flight.estimated_departure.asc()).all()

    results: list[dict[str, Any]] = []
    for cand in candidates:
        open_seats = [
            s.seat_number
            for s in db.query(FlightSeat)
            .filter(FlightSeat.flight_id == cand.id, FlightSeat.is_available.is_(True))
            .order_by(FlightSeat.seat_number.asc())
            .all()
        ]
        if not open_seats:
            continue

        dep = cand.estimated_departure
        arr = cand.estimated_arrival
        duration_min = max(30, int((arr - dep).total_seconds() // 60))
        fare_diff = round(max(0.0, cand.base_fare - booking.fare_paid), 2)

        score = 92
        if cand.stops > 0:
            score -= 18
        if cand.delay_minutes > 0:
            score -= min(25, cand.delay_minutes // 5)
        if cand.airline_code == current_flight.airline_code:
            score += 5
        if len(open_seats) >= 5:
            score += 3
        score = max(40, min(99, score))

        reasons = []
        if cand.status == "ON_TIME":
            reasons.append("Operating on time")
        if cand.stops == 0:
            reasons.append("Direct nonstop service")
        else:
            reasons.append(f"{cand.stops} stop")
        if cand.estimated_arrival < current_flight.estimated_arrival:
            saved_min = int(
                (current_flight.estimated_arrival - cand.estimated_arrival).total_seconds() // 60
            )
            reasons.append(f"Arrives {saved_min} min earlier than disrupted flight")
        if cand.airline_code == current_flight.airline_code:
            reasons.append("Same-carrier fee waiver eligible")

        serialized = serialize_flight(cand)
        serialized.update(
            {
                "duration_minutes": duration_min,
                "fare_difference": 0.0
                if cand.airline_code == current_flight.airline_code
                else fare_diff,
                "suitability_score": score,
                "recommendation_reason": " • ".join(reasons),
                "available_seat_numbers": open_seats,
                "data_source": "SYNTHETIC_DB",
                "is_live_external": False,
            }
        )
        results.append(serialized)

    if not include_external:
        results.sort(key=lambda item: (-item["suitability_score"], item["estimated_arrival"]))
        return results

    dep_date = current_flight.scheduled_departure.strftime("%Y-%m-%d")
    seen_flight_nums = {r["flight_number"] for r in results}
    oag_items: list[dict[str, Any]] = []
    try:
        oag_items.extend(
            oag_client.get_flight_instances(
                origin_code=current_flight.origin_code,
                destination_code=current_flight.destination_code,
                departure_date=dep_date,
                limit=6,
            )
        )
        oag_items.extend(
            oag_client.get_connections(
                origin_code=current_flight.origin_code,
                destination_code=current_flight.destination_code,
                departure_date=dep_date,
                limit=4,
            )
        )
    except Exception:
        oag_items = []

    for item in oag_items:
        fn = item.get("flight_number")
        if not fn or fn == current_flight.flight_number or fn in seen_flight_nums:
            continue
        seen_flight_nums.add(fn)
        cache_manager.set_json(f"oag:offer:{item['id']}", item, ttl_seconds=900)
        results.append(item)

    results.sort(key=lambda item: (-item["suitability_score"], item["estimated_arrival"]))
    return results


def calculate_connection_risk(booking: PNRBooking) -> dict[str, Any] | None:
    if not booking.connecting_flight:
        return None
    inbound = booking.active_flight
    outbound = booking.connecting_flight
    layover_minutes = int(
        (outbound.estimated_departure - inbound.estimated_arrival).total_seconds() // 60
    )
    min_connect = 75

    if inbound.status == "CANCELLED":
        risk = "CRITICAL"
        msg = f"Inbound {inbound.flight_number} is CANCELLED; connection {outbound.flight_number} will be missed."
    elif layover_minutes < 30:
        risk = "HIGH"
        msg = f"Only {layover_minutes} min connection buffer at {inbound.destination_code} (minimum {min_connect} min required)."
    elif layover_minutes < min_connect:
        risk = "MEDIUM"
        msg = f"Tight {layover_minutes} min transfer at {inbound.destination_code}; brisk gate transfer required."
    else:
        risk = "LOW"
        msg = f"Comfortable {layover_minutes} min transfer window before {outbound.flight_number}."

    return {
        "has_connection": True,
        "connecting_flight_number": outbound.flight_number,
        "connecting_route": f"{outbound.origin_code}->{outbound.destination_code}",
        "layover_minutes": layover_minutes,
        "minimum_connect_minutes": min_connect,
        "risk_level": risk,
        "summary": msg,
    }


def apply_flight_disruption(
    db: Session,
    *,
    flight: Flight,
    status: str,
    delay_minutes: int,
    disruption_reason: str | None,
    estimated_departure: datetime | None,
    estimated_arrival: datetime | None,
    gate: str | None,
    terminal: str | None,
    available_seats_override: int | None,
    trigger_recovery: bool,
    actor_id: str,
    actor_role: str,
) -> tuple[Flight, DisruptionEvent | None, list[dict[str, Any]]]:
    old_gate = flight.gate
    flight.status = status

    if status == "CANCELLED":
        flight.disruption_reason = (
            disruption_reason or "Operational cancellation issued by Airline Operations"
        )
        flight.boarding_status = "NOT_STARTED"
    elif status == "DELAYED":
        if estimated_departure and estimated_arrival:
            if estimated_arrival <= estimated_departure:
                raise ValueError("Estimated arrival must be after estimated departure.")
            flight.estimated_departure = estimated_departure
            flight.estimated_arrival = estimated_arrival
            flight.delay_minutes = max(
                0, int((estimated_departure - flight.scheduled_departure).total_seconds() // 60)
            )
        else:
            flight.delay_minutes = delay_minutes
            flight.estimated_departure = flight.scheduled_departure + timedelta(minutes=delay_minutes)
            flight.estimated_arrival = flight.scheduled_arrival + timedelta(minutes=delay_minutes)
        flight.disruption_reason = (
            disruption_reason or f"Flight delayed by {flight.delay_minutes} minutes"
        )
    elif status == "ON_TIME":
        flight.estimated_departure = flight.scheduled_departure
        flight.estimated_arrival = flight.scheduled_arrival
        flight.delay_minutes = 0
        flight.disruption_reason = None
        if flight.boarding_status in {"DEPARTED", "LANDED"}:
            flight.boarding_status = "NOT_STARTED"
    elif status == "BOARDING":
        flight.boarding_status = "BOARDING"
    elif status == "DEPARTED":
        flight.boarding_status = "DEPARTED"
    elif status == "LANDED":
        flight.boarding_status = "LANDED"

    if gate:
        flight.gate = gate
    if terminal:
        flight.terminal = terminal

    if available_seats_override is not None:
        seats = (
            db.query(FlightSeat)
            .filter(FlightSeat.flight_id == flight.id)
            .order_by(FlightSeat.seat_number.asc())
            .all()
        )
        booked_seats = {
            b.seat_number
            for b in db.query(PNRBooking).filter(PNRBooking.active_flight_id == flight.id).all()
        }
        open_target = available_seats_override
        open_count = 0
        for s in seats:
            if s.seat_number in booked_seats:
                s.is_available = False
            elif open_count < open_target:
                s.is_available = True
                open_count += 1
            else:
                s.is_available = False
        flight.available_seats = open_count

    bookings = (
        db.query(PNRBooking)
        .options(
            joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
            joinedload(PNRBooking.airline),
            joinedload(PNRBooking.active_flight).joinedload(Flight.airline),
            joinedload(PNRBooking.rebooking_history),
        )
        .filter(PNRBooking.active_flight_id == flight.id)
        .all()
    )

    disruption_event: DisruptionEvent | None = None
    notified_payloads: list[dict[str, Any]] = []

    if status in {"CANCELLED", "DELAYED"}:
        disruption_event = DisruptionEvent(
            airline_id=flight.airline_id,
            flight_id=flight.id,
            event_type=status,
            delay_minutes=flight.delay_minutes,
            reason=flight.disruption_reason or status,
            affected_bookings_count=len(bookings),
            recovery_triggered=trigger_recovery,
            created_by_staff_id=actor_id,
        )
        db.add(disruption_event)
        db.flush()

        for b in bookings:
            if b.booking_status in {"CONFIRMED", "REBOOKED"}:
                b.booking_status = "DISRUPTED"
            offers = (
                generate_recovery_offers_for_booking(
                    db, booking=b, disruption_event=disruption_event
                )
                if trigger_recovery
                else []
            )
            unlocked_vouchers = auto_unlock_disruption_vouchers(
                db,
                booking=b,
                actor_id=actor_id,
                actor_role=actor_role or "staff",
            )
            msg = (
                f"Flight {flight.flight_number} ({flight.origin_code}->{flight.destination_code}) is {status}"
                + (f" by {flight.delay_minutes}m." if flight.delay_minutes else ".")
                + (f" {len(offers)} recovery option(s) are ready." if offers else "")
                + (
                    " QR-code Food & Hotel vouchers have been automatically unlocked."
                    if unlocked_vouchers
                    else ""
                )
            )
            create_notification(
                db,
                user_id=b.passenger.user_id,
                airline_id=flight.airline_id,
                booking_id=b.id,
                flight_id=flight.id,
                audience="PASSENGER",
                notification_type="CANCELLATION" if status == "CANCELLED" else "DELAY",
                title=f"Flight {flight.flight_number} {status}",
                message=msg,
            )
            notified_payloads.append(
                {
                    "user_id": b.passenger.user_id,
                    "airline_id": flight.airline_id,
                    "pnr": b.pnr,
                    "flight_number": flight.flight_number,
                    "status": status,
                    "delay_minutes": flight.delay_minutes,
                    "offers_count": len(offers),
                    "unlocked_vouchers": [v.voucher_type for v in unlocked_vouchers],
                    "message": msg,
                }
            )

        create_notification(
            db,
            airline_id=flight.airline_id,
            flight_id=flight.id,
            audience="AIRLINE_STAFF",
            notification_type="DISRUPTION_LOGGED",
            title=f"{flight.flight_number} marked {status}",
            message=f"{len(bookings)} passenger booking(s) affected. Recovery offers generated: {trigger_recovery}.",
        )
    elif status == "ON_TIME":
        from app.models.entities import RecoveryOffer

        for b in bookings:
            if b.booking_status == "DISRUPTED":
                b.booking_status = "CONFIRMED"
                if b.recovery_status in {"OFFERED", "NONE", "DECLINED"}:
                    b.recovery_status = "NONE"
                pending_offers = (
                    db.query(RecoveryOffer)
                    .filter(
                        RecoveryOffer.booking_id == b.id,
                        RecoveryOffer.status == "PENDING",
                    )
                    .all()
                )
                for off in pending_offers:
                    off.status = "EXPIRED"
                msg = f"Flight {flight.flight_number} ({flight.origin_code}->{flight.destination_code}) has been restored to ON TIME."
                create_notification(
                    db,
                    user_id=b.passenger.user_id,
                    airline_id=flight.airline_id,
                    booking_id=b.id,
                    flight_id=flight.id,
                    audience="PASSENGER",
                    notification_type="STATUS_RESTORED",
                    title=f"Flight {flight.flight_number} Restored ON TIME",
                    message=msg,
                )
                notified_payloads.append(
                    {
                        "user_id": b.passenger.user_id,
                        "airline_id": flight.airline_id,
                        "pnr": b.pnr,
                        "flight_number": flight.flight_number,
                        "status": "ON_TIME",
                        "delay_minutes": 0,
                        "message": msg,
                    }
                )
    elif gate and gate != old_gate:
        for b in bookings:
            msg = f"Gate changed to {flight.terminal} / Gate {flight.gate} for {flight.flight_number}."
            create_notification(
                db,
                user_id=b.passenger.user_id,
                airline_id=flight.airline_id,
                booking_id=b.id,
                flight_id=flight.id,
                audience="PASSENGER",
                notification_type="GATE_CHANGE",
                title=f"Gate Update: {flight.flight_number}",
                message=msg,
            )
            notified_payloads.append(
                {
                    "user_id": b.passenger.user_id,
                    "airline_id": flight.airline_id,
                    "pnr": b.pnr,
                    "flight_number": flight.flight_number,
                    "message": msg,
                }
            )

    db.add(
        AuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            airline_id=flight.airline_id,
            action="FLIGHT_DISRUPTION_UPDATE",
            resource_type="flight",
            resource_id=flight.flight_number,
            details=f"status={flight.status}, delay={flight.delay_minutes}m, reason={flight.disruption_reason}",
        )
    )
    db.commit()
    db.refresh(flight)
    cache_manager.invalidate("flights:", "ops:overview")
    return flight, disruption_event, notified_payloads


def create_flight(
    db: Session,
    *,
    flight_number: str,
    airline: Airline,
    origin_code: str,
    destination_code: str,
    scheduled_departure: datetime,
    scheduled_arrival: datetime,
    terminal: str,
    gate: str,
    aircraft_type: str,
    stops: int,
    base_fare: float,
    seat_count: int,
    actor_id: str,
) -> Flight:
    from app.core.seed import _seat_layout

    if origin_code.upper() == destination_code.upper():
        raise ValueError("Origin and destination airports must be different.")
    if scheduled_arrival <= scheduled_departure:
        raise ValueError("Scheduled arrival must be after scheduled departure.")
    if db.query(Flight).filter(Flight.flight_number == flight_number.upper()).first():
        raise ValueError(f"Flight number '{flight_number.upper()}' already exists.")
    if not db.query(Airport).filter(Airport.code == origin_code.upper()).first():
        raise ValueError(f"Unknown origin airport '{origin_code}'.")
    if not db.query(Airport).filter(Airport.code == destination_code.upper()).first():
        raise ValueError(f"Unknown destination airport '{destination_code}'.")

    flight = Flight(
        flight_number=flight_number.upper(),
        airline_code=airline.code,
        airline_id=airline.id,
        origin_code=origin_code.upper(),
        destination_code=destination_code.upper(),
        scheduled_departure=scheduled_departure,
        scheduled_arrival=scheduled_arrival,
        estimated_departure=scheduled_departure,
        estimated_arrival=scheduled_arrival,
        status="ON_TIME",
        boarding_status="NOT_STARTED",
        delay_minutes=0,
        terminal=terminal,
        gate=gate,
        aircraft_type=aircraft_type,
        stops=stops,
        base_fare=base_fare,
        total_seats=seat_count,
        available_seats=seat_count,
        data_source="STAFF_CREATED",
    )
    db.add(flight)
    db.flush()
    for seat_num, cabin, pos in _seat_layout(seat_count):
        db.add(
            FlightSeat(
                flight_id=flight.id,
                seat_number=seat_num,
                cabin_class=cabin,
                seat_position=pos,
                is_available=True,
            )
        )
    db.add(
        AuditLog(
            actor_id=actor_id,
            actor_role="staff",
            airline_id=airline.id,
            action="FLIGHT_CREATED",
            resource_type="flight",
            resource_id=flight.flight_number,
            details=f"{flight.origin_code}->{flight.destination_code}, seats={seat_count}",
        )
    )
    db.commit()
    db.refresh(flight)
    cache_manager.invalidate("flights:", "ops:overview")
    return flight


def update_flight_details(
    db: Session,
    *,
    flight: Flight,
    updates: dict[str, Any],
    actor_id: str,
) -> tuple[Flight, list[dict[str, Any]]]:
    old_gate = flight.gate
    old_boarding = flight.boarding_status

    for field in (
        "scheduled_departure",
        "scheduled_arrival",
        "estimated_departure",
        "estimated_arrival",
        "terminal",
        "gate",
        "aircraft_type",
        "status",
        "boarding_status",
        "delay_minutes",
        "disruption_reason",
        "base_fare",
    ):
        if updates.get(field) is not None:
            setattr(flight, field, updates[field])

    if flight.scheduled_arrival <= flight.scheduled_departure:
        raise ValueError("Scheduled arrival must be after scheduled departure.")
    if flight.estimated_arrival <= flight.estimated_departure:
        raise ValueError("Estimated arrival must be after estimated departure.")

    if updates.get("boarding_status") == "BOARDING" and flight.status == "ON_TIME":
        flight.status = "BOARDING"

    bookings = (
        db.query(PNRBooking)
        .options(joinedload(PNRBooking.passenger))
        .filter(PNRBooking.active_flight_id == flight.id)
        .all()
    )
    notifs: list[dict[str, Any]] = []
    if updates.get("gate") and updates["gate"] != old_gate:
        for b in bookings:
            msg = f"Gate changed to {flight.terminal} / Gate {flight.gate} for {flight.flight_number}."
            create_notification(
                db,
                user_id=b.passenger.user_id,
                airline_id=flight.airline_id,
                booking_id=b.id,
                flight_id=flight.id,
                audience="PASSENGER",
                notification_type="GATE_CHANGE",
                title=f"Gate Change: {flight.flight_number}",
                message=msg,
            )
            notifs.append({"user_id": b.passenger.user_id, "airline_id": flight.airline_id, "message": msg})
    if updates.get("boarding_status") and updates["boarding_status"] != old_boarding:
        if updates["boarding_status"] in {"BOARDING", "FINAL_CALL"}:
            for b in bookings:
                msg = f"Flight {flight.flight_number} is now {updates['boarding_status'].replace('_', ' ')} at {flight.terminal} Gate {flight.gate}."
                create_notification(
                    db,
                    user_id=b.passenger.user_id,
                    airline_id=flight.airline_id,
                    booking_id=b.id,
                    flight_id=flight.id,
                    audience="PASSENGER",
                    notification_type="BOARDING",
                    title=f"Boarding Update: {flight.flight_number}",
                    message=msg,
                )
                notifs.append({"user_id": b.passenger.user_id, "airline_id": flight.airline_id, "message": msg})

    db.add(
        AuditLog(
            actor_id=actor_id,
            actor_role="staff",
            airline_id=flight.airline_id,
            action="FLIGHT_UPDATED",
            resource_type="flight",
            resource_id=flight.flight_number,
            details=f"status={flight.status}, boarding={flight.boarding_status}, gate={flight.gate}",
        )
    )
    db.commit()
    db.refresh(flight)
    cache_manager.invalidate("flights:", "ops:overview")
    return flight, notifs


_COMMON_AIRPORT_CITIES: dict[str, tuple[str, str]] = {
    "DEL": ("New Delhi", "India"),
    "BOM": ("Mumbai", "India"),
    "BLR": ("Bengaluru", "India"),
    "TRV": ("Thiruvananthapuram", "India"),
    "MAA": ("Chennai", "India"),
    "HYD": ("Hyderabad", "India"),
    "CCU": ("Kolkata", "India"),
    "COK": ("Kochi", "India"),
    "GOX": ("Goa Mopa", "India"),
    "PNQ": ("Pune", "India"),
    "NAG": ("Nagpur", "India"),
    "DXB": ("Dubai", "UAE"),
    "SIN": ("Singapore", "Singapore"),
    "ICN": ("Seoul Incheon", "South Korea"),
    "JED": ("Jeddah", "Saudi Arabia"),
    "RUH": ("Riyadh", "Saudi Arabia"),
    "YVR": ("Vancouver", "Canada"),
    "YUL": ("Montreal", "Canada"),
    "ADD": ("Addis Ababa", "Ethiopia"),
    "DAR": ("Dar es Salaam", "Tanzania"),
    "LHR": ("London Heathrow", "UK"),
}


def sync_oag_route_flights_for_airline(
    db: Session,
    *,
    airline: Airline,
    origin_code: str,
    destination_code: str,
    date_str: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Fetch cached OAG flights for a specific route & date and upsert matching carrier flights."""
    from app.core.seed import _seat_layout

    orig = origin_code.strip().upper()
    dest = destination_code.strip().upper()
    if not orig or not dest or orig == dest:
        return []

    oag_items, _, _ = oag_client.get_flight_instances_with_status(
        origin_code=orig,
        destination_code=dest,
        departure_date=date_str,
        carrier_code=airline.code,
        limit=limit,
    )
    if not oag_items:
        return []

    for code in (orig, dest):
        if not db.query(Airport).filter(Airport.code == code).first():
            city, country = _COMMON_AIRPORT_CITIES.get(code, (code, "International"))
            db.add(
                Airport(
                    code=code,
                    name=f"{city} International Airport",
                    city=city,
                    country=country,
                )
            )
            db.flush()

    synced: list[Flight] = []
    for idx, item in enumerate(oag_items):
        if str(item.get("airline_code") or "").upper() != airline.code.upper():
            continue
        fn = str(item["flight_number"]).upper()
        dep_dt = datetime.fromisoformat(str(item["scheduled_departure"]))
        arr_dt = datetime.fromisoformat(str(item["scheduled_arrival"]))
        if arr_dt <= dep_dt:
            arr_dt = dep_dt + timedelta(hours=2)

        existing = db.query(Flight).filter(Flight.flight_number == fn).first()
        if existing:
            booked_count = (
                db.query(PNRBooking).filter(PNRBooking.active_flight_id == existing.id).count()
            )
            if existing.status == "ON_TIME" and booked_count == 0:
                existing.scheduled_departure = dep_dt
                existing.scheduled_arrival = arr_dt
                existing.estimated_departure = dep_dt
                existing.estimated_arrival = arr_dt
                existing.origin_code = orig
                existing.destination_code = dest
                existing.data_source = str(item.get("data_source") or "OAG_FLIGHT_INFO")
                if item.get("terminal"):
                    existing.terminal = str(item["terminal"])[:16]
            synced.append(existing)
            continue

        seat_count = 16
        flight = Flight(
            flight_number=fn,
            airline_code=airline.code,
            airline_id=airline.id,
            origin_code=orig,
            destination_code=dest,
            scheduled_departure=dep_dt,
            scheduled_arrival=arr_dt,
            estimated_departure=dep_dt,
            estimated_arrival=arr_dt,
            status="ON_TIME",
            boarding_status="NOT_STARTED",
            delay_minutes=0,
            terminal=str(item.get("terminal") or airline.default_terminal or "T1")[:16],
            gate=f"A{(idx % 8) + 1}",
            aircraft_type=str(item.get("aircraft_type") or "Commercial Jet")[:48],
            stops=int(item.get("stops") or 0),
            base_fare=float(item.get("base_fare") or 175.0),
            total_seats=seat_count,
            available_seats=seat_count,
            data_source=str(item.get("data_source") or "OAG_FLIGHT_INFO"),
        )
        db.add(flight)
        db.flush()
        for seat_num, cabin, pos in _seat_layout(seat_count):
            db.add(
                FlightSeat(
                    flight_id=flight.id,
                    seat_number=seat_num,
                    cabin_class=cabin,
                    seat_position=pos,
                    is_available=True,
                )
            )
        synced.append(flight)

    db.commit()
    cache_manager.invalidate("flights:", "ops:overview")
    return [serialize_flight(f) for f in synced]


def sync_oag_flights_for_airline(
    db: Session,
    *,
    airline: Airline,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Fetch up to 10 cached OAG live flights for an airline and persist them as bookable/manageable DB flights."""
    from app.core.seed import _seat_layout

    oag_items = oag_client.get_carrier_flights(airline.code, limit=limit)
    if not oag_items:
        return []

    synced: list[Flight] = []
    for idx, item in enumerate(oag_items[:limit]):
        fn = str(item["flight_number"]).upper()
        orig = str(item["origin_code"]).upper()[:8]
        dest = str(item["destination_code"]).upper()[:8]
        if not fn or not orig or not dest or orig == dest:
            continue

        for code in (orig, dest):
            if not db.query(Airport).filter(Airport.code == code).first():
                city, country = _COMMON_AIRPORT_CITIES.get(code, (code, "International"))
                db.add(
                    Airport(
                        code=code,
                        name=f"{city} International Airport",
                        city=city,
                        country=country,
                    )
                )
                db.flush()

        dep_dt = datetime.fromisoformat(str(item["scheduled_departure"]))
        arr_dt = datetime.fromisoformat(str(item["scheduled_arrival"]))
        if arr_dt <= dep_dt:
            arr_dt = dep_dt + timedelta(hours=2)

        existing = db.query(Flight).filter(Flight.flight_number == fn).first()
        if existing:
            # Never overwrite an actively disrupted or passenger-booked schedule
            booked_count = (
                db.query(PNRBooking).filter(PNRBooking.active_flight_id == existing.id).count()
            )
            if existing.status == "ON_TIME" and booked_count == 0:
                existing.scheduled_departure = dep_dt
                existing.scheduled_arrival = arr_dt
                existing.estimated_departure = dep_dt
                existing.estimated_arrival = arr_dt
                existing.origin_code = orig
                existing.destination_code = dest
                existing.terminal = str(item.get("terminal") or existing.terminal or "T1")
                existing.aircraft_type = str(item.get("aircraft_type") or existing.aircraft_type)[:48]
            existing.data_source = str(item.get("data_source") or "OAG_FLIGHT_INFO")
            synced.append(existing)
            continue

        seat_count = 16
        flight = Flight(
            flight_number=fn,
            airline_code=airline.code,
            airline_id=airline.id,
            origin_code=orig,
            destination_code=dest,
            scheduled_departure=dep_dt,
            scheduled_arrival=arr_dt,
            estimated_departure=dep_dt,
            estimated_arrival=arr_dt,
            status="ON_TIME",
            boarding_status="NOT_STARTED",
            delay_minutes=0,
            terminal=str(item.get("terminal") or airline.default_terminal or "T1"),
            gate=f"A{(idx % 8) + 1}",
            aircraft_type=str(item.get("aircraft_type") or "Commercial Jet")[:48],
            stops=int(item.get("stops") or 0),
            base_fare=float(item.get("base_fare") or 175.0),
            total_seats=seat_count,
            available_seats=seat_count,
            data_source=str(item.get("data_source") or "OAG_FLIGHT_INFO"),
        )
        db.add(flight)
        db.flush()
        for seat_num, cabin, pos in _seat_layout(seat_count):
            db.add(
                FlightSeat(
                    flight_id=flight.id,
                    seat_number=seat_num,
                    cabin_class=cabin,
                    seat_position=pos,
                    is_available=True,
                )
            )
        synced.append(flight)

    db.commit()
    cache_manager.invalidate("flights:", "ops:overview")
    hydrated_ids = [f.id for f in synced]
    if not hydrated_ids:
        return []
    hydrated = (
        db.query(Flight)
        .options(joinedload(Flight.airline), joinedload(Flight.origin), joinedload(Flight.destination))
        .filter(Flight.id.in_(hydrated_ids))
        .order_by(Flight.scheduled_departure.asc())
        .all()
    )
    return [serialize_flight(f) for f in hydrated]


def get_airport_info(db: Session, airport_code: str) -> dict[str, Any] | None:
    cache_key = f"airports:{airport_code.upper()}"
    cached = cache_manager.get_json(cache_key)
    if cached is not None:
        return cached
    ap = db.query(Airport).filter(Airport.code == airport_code.upper()).first()
    if not ap:
        return None
    data = {
        "code": ap.code,
        "name": ap.name,
        "city": ap.city,
        "country": ap.country,
        "timezone_name": ap.timezone_name,
        "terminals": ap.terminals,
        "lounges": ap.lounges,
        "transfer_desk_location": ap.transfer_desk_location,
        "data_source": "SYNTHETIC_DB",
    }
    oag_master = oag_client.get_airport_master_data(airport_code)
    if oag_master:
        data["oag_master_data"] = oag_master["record"]
        data["oag_master_source"] = oag_master["source"]
    cache_manager.set_json(cache_key, data, ttl_seconds=120)
    return data


def compute_ops_overview(db: Session, airline: Airline) -> dict[str, Any]:
    flights = (
        db.query(Flight)
        .options(joinedload(Flight.origin))
        .filter(Flight.airline_id == airline.id)
        .all()
    )
    bookings = (
        db.query(PNRBooking)
        .options(joinedload(PNRBooking.active_flight))
        .filter(PNRBooking.airline_id == airline.id)
        .all()
    )
    rebookings = (
        db.query(RebookingHistory).filter(RebookingHistory.airline_id == airline.id).all()
    )
    vouchers = db.query(Voucher).filter(Voucher.airline_id == airline.id).all()
    alerts_count = (
        db.query(Notification)
        .filter(Notification.airline_id == airline.id, Notification.audience == "AIRLINE_STAFF")
        .count()
    )

    today_str = _to_local_date_str(datetime.now(timezone.utc), "Asia/Kolkata")
    booking_tags = {b.baggage_tag for b in bookings}

    try:
        all_bag_events = mongo_store.get_all_events()
        bag_events = [
            ev
            for ev in all_bag_events
            if ev.get("airline_id") == airline.id or ev.get("baggage_tag") in booking_tags
        ]
    except BaggageStoreUnavailableError:
        bag_events = []

    latest_by_tag: dict[str, str] = {}
    for ev in bag_events:
        latest_by_tag[ev["baggage_tag"]] = ev["stage"]
    exception_stages = {"EXCEPTION", "DELAYED", "MISROUTED", "MISSING"}

    affected = [
        b
        for b in bookings
        if b.booking_status == "DISRUPTED"
        or (b.active_flight and b.active_flight.status in {"DELAYED", "CANCELLED"})
    ]
    pending = [
        b
        for b in bookings
        if (b.booking_status == "DISRUPTED" or b.recovery_status == "OFFERED")
        and b.active_flight
        and b.active_flight.status in {"DELAYED", "CANCELLED"}
    ]

    return {
        "airline_id": airline.id,
        "airline_code": airline.code,
        "airline_name": airline.name,
        "total_flights": len(flights),
        "total_upcoming_flights": sum(1 for f in flights if f.status not in {"LANDED", "CANCELLED"}),
        "flights_operating_today": sum(
            1
            for f in flights
            if _to_local_date_str(
                f.scheduled_departure, f.origin.timezone_name if f.origin else "Asia/Kolkata"
            )
            == today_str
        ),
        "on_time_flights": sum(1 for f in flights if f.status == "ON_TIME"),
        "scheduled_flights": sum(1 for f in flights if f.status in {"ON_TIME", "BOARDING"}),
        "delayed_flights": sum(1 for f in flights if f.status == "DELAYED"),
        "cancelled_flights": sum(1 for f in flights if f.status == "CANCELLED"),
        "passengers_booked": len(bookings),
        "affected_passengers": len(affected),
        "successful_rebookings": len(rebookings),
        "pending_rebookings": len(pending),
        "pending_rebooking_requests": len(pending),
        "baggage_in_transit": sum(
            1 for st in latest_by_tag.values() if st in {"LOADED", "IN_TRANSIT", "TRANSFER"}
        ),
        "vouchers_issued": len(vouchers),
        "vouchers_redeemed": sum(1 for v in vouchers if v.status == "REDEEMED"),
        "baggage_transfers": sum(1 for ev in bag_events if ev.get("stage") == "TRANSFER"),
        "baggage_exceptions": sum(
            1 for st in latest_by_tag.values() if st in exception_stages
        ),
        "operational_alerts": alerts_count,
    }

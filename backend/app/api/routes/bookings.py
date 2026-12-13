"""Passenger booking, alternative search, rebooking, boarding pass, and voucher routes."""

from __future__ import annotations

from app.core.database import get_db
from app.core.security import get_current_user
from app.integrations.kafka_bus import event_bus
from app.models.entities import AuditLog, BoardingPass, Notification, RecoveryOffer, User, Voucher
from app.schemas.schemas import (
    BookingCreateRequest,
    RebookRequest,
    RecoveryOfferRespondRequest,
    VoucherIssueRequest,
)
from app.services.booking_service import (
    create_booking_for_passenger,
    execute_atomic_rebooking,
    get_authorized_booking,
    get_bookings_for_user,
    respond_to_recovery_offer,
    serialize_boarding_pass,
    serialize_booking_detail,
)
from app.services.flight_service import search_alternative_flights
from app.services.recovery_service import (
    create_notification,
    serialize_notification,
    serialize_recovery_offer,
)
from app.services.voucher_service import issue_voucher_for_booking, serialize_voucher
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

router = APIRouter(tags=["Passenger Recovery"])


@router.get("/bookings")
def list_my_bookings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bookings = get_bookings_for_user(db, current_user)
    return [serialize_booking_detail(db, b) for b in bookings]


@router.post("/bookings", status_code=201)
async def create_booking(
    payload: BookingCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        detail = create_booking_for_passenger(
            db,
            user=current_user,
            flight_ref=payload.flight_ref,
            connecting_flight_ref=payload.connecting_flight_ref,
            requested_seat=payload.seat_number,
            check_in_baggage=payload.check_in_baggage,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await event_bus.publish(
        topic="booking-events",
        event_type="BOOKING_CREATED",
        payload={
            "pnr": detail["pnr"],
            "airline_id": detail["airline_id"],
            "user_id": current_user.id,
            "flight_number": detail["active_flight"]["flight_number"],
            "seat_number": detail["seat_number"],
        },
    )
    return detail


@router.get("/bookings/{booking_ref}")
def get_booking(
    booking_ref: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        booking = get_authorized_booking(db, current_user, booking_ref)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return serialize_booking_detail(db, booking)


@router.get("/bookings/{booking_ref}/alternatives")
def get_booking_alternatives(
    booking_ref: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        booking = get_authorized_booking(db, current_user, booking_ref)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if (
        booking.active_flight.status not in {"DELAYED", "CANCELLED"}
        and booking.booking_status != "DISRUPTED"
    ):
        return []
    return search_alternative_flights(db, booking)


@router.post("/bookings/rebook")
async def rebook_booking(
    payload: RebookRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        booking = get_authorized_booking(db, current_user, payload.booking_id)
        result = execute_atomic_rebooking(
            db,
            booking=booking,
            target_flight_ref=payload.target_flight_id,
            requested_seat=payload.seat_number,
            reason=payload.reason,
            actor=current_user,
            initiated_by=current_user.role,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await event_bus.publish(
        topic="booking-events",
        event_type="BOOKING_REBOOKED",
        payload={
            "pnr": result["booking"]["pnr"],
            "airline_id": result["airline_id"],
            "user_id": result["user_id"],
            "from_flight": result["from_flight"],
            "to_flight": result["to_flight"],
            "seat_number": result["seat_number"],
            "legacy_confirmation": result["legacy_sync"]["confirmation_code"],
        },
    )
    return result


@router.post("/bookings/{booking_ref}/checkin")
async def checkin_booking(
    booking_ref: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        booking = get_authorized_booking(db, current_user, booking_ref)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if booking.active_flight.status == "CANCELLED":
        raise HTTPException(
            status_code=400,
            detail="Cannot check in to a cancelled flight. Please rebook first.",
        )

    booking.checkin_status = "CHECKED_IN"
    db.add(
        AuditLog(
            actor_id=current_user.id,
            actor_role=current_user.role,
            airline_id=booking.airline_id,
            action="PASSENGER_CHECKIN",
            resource_type="pnr_booking",
            resource_id=booking.pnr,
            details=f"flight={booking.active_flight.flight_number}, seat={booking.seat_number}",
        )
    )
    create_notification(
        db,
        user_id=booking.passenger.user_id,
        airline_id=booking.airline_id,
        booking_id=booking.id,
        flight_id=booking.active_flight_id,
        audience="PASSENGER",
        notification_type="CHECKIN_CONFIRMED",
        title=f"Checked In: {booking.active_flight.flight_number}",
        message=f"Online check-in completed for PNR {booking.pnr}, Seat {booking.seat_number}.",
    )
    db.commit()
    hydrated = get_authorized_booking(db, current_user, booking.id)
    detail = serialize_booking_detail(db, hydrated)
    await event_bus.publish(
        topic="booking-events",
        event_type="BOOKING_CHECKED_IN",
        payload={
            "pnr": booking.pnr,
            "airline_id": booking.airline_id,
            "user_id": booking.passenger.user_id,
            "flight_number": booking.active_flight.flight_number,
        },
    )
    return detail


@router.get("/bookings/{booking_ref}/boarding-pass")
def get_active_boarding_pass(
    booking_ref: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        booking = get_authorized_booking(db, current_user, booking_ref)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    bp = (
        db.query(BoardingPass)
        .filter(BoardingPass.booking_id == booking.id, BoardingPass.is_active.is_(True))
        .order_by(BoardingPass.issued_at.desc())
        .first()
    )
    if not bp:
        raise HTTPException(status_code=404, detail="No active boarding pass found.")
    return serialize_boarding_pass(bp, booking, booking.active_flight)


@router.post("/vouchers/issue")
async def issue_voucher(
    payload: VoucherIssueRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        booking = get_authorized_booking(db, current_user, payload.booking_id)
        voucher = issue_voucher_for_booking(
            db,
            booking=booking,
            voucher_type=payload.voucher_type,
            actor=current_user,
            reason=payload.reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    data = serialize_voucher(voucher, booking.pnr)
    await event_bus.publish(
        topic="voucher-events",
        event_type="VOUCHER_ISSUED",
        payload={**data, "user_id": booking.passenger.user_id},
    )
    return data


@router.get("/vouchers/my")
def list_my_vouchers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bookings = get_bookings_for_user(db, current_user)
    booking_ids = [b.id for b in bookings]
    if not booking_ids:
        return []
    vouchers = (
        db.query(Voucher)
        .filter(Voucher.booking_id.in_(booking_ids))
        .order_by(Voucher.issued_at.desc())
        .all()
    )
    return [serialize_voucher(v) for v in vouchers]


@router.get("/recovery/offers")
def list_my_recovery_offers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bookings = get_bookings_for_user(db, current_user)
    booking_map = {b.id: b.pnr for b in bookings}
    if not booking_map:
        return []
    offers = (
        db.query(RecoveryOffer)
        .filter(RecoveryOffer.booking_id.in_(list(booking_map.keys())))
        .order_by(RecoveryOffer.created_at.desc())
        .all()
    )
    return [serialize_recovery_offer(o, booking_map.get(o.booking_id)) for o in offers]


@router.post("/recovery/offers/{offer_id}/respond")
async def respond_recovery_offer(
    offer_id: str,
    payload: RecoveryOfferRespondRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        res = respond_to_recovery_offer(
            db,
            offer_id=offer_id,
            decision=payload.decision,
            user=current_user,
            seat_number=payload.seat_number,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if res.get("decision") == "ACCEPTED":
        await event_bus.publish(
            topic="booking-events",
            event_type="BOOKING_REBOOKED",
            payload={
                "pnr": res["booking"]["pnr"],
                "airline_id": res["airline_id"],
                "user_id": res["user_id"],
                "from_flight": res["from_flight"],
                "to_flight": res["to_flight"],
                "seat_number": res["seat_number"],
                "legacy_confirmation": res["legacy_sync"]["confirmation_code"],
            },
        )
    else:
        b = res["booking"]
        await event_bus.publish(
            topic="booking-events",
            event_type="RECOVERY_OFFER_DECLINED",
            payload={
                "pnr": b["pnr"],
                "airline_id": b["airline_id"],
                "user_id": current_user.id,
            },
        )
    return res


@router.get("/notifications")
def list_my_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notes = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.audience == "PASSENGER")
        .order_by(Notification.created_at.desc())
        .limit(100)
        .all()
    )
    return [serialize_notification(n) for n in notes]


@router.post("/notifications/{notif_id}/read")
def mark_notification_read(
    notif_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")
    if notif.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized notification access.")
    notif.is_read = True
    db.commit()
    return serialize_notification(notif)


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notes = (
        db.query(Notification)
        .filter(
            Notification.user_id == current_user.id,
            Notification.audience == "PASSENGER",
            Notification.is_read.is_(False),
        )
        .all()
    )
    for n in notes:
        n.is_read = True
    db.commit()
    return {"updated": len(notes)}

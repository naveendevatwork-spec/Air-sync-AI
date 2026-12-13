"""Multi-airline voucher eligibility rules, QR generation, and tenant-safe redemption."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.models.entities import (
    AuditLog,
    PNRBooking,
    User,
    Voucher,
    VoucherRedemption,
)
from sqlalchemy.orm import Session


def evaluate_voucher_eligibility(booking: PNRBooking) -> dict[str, Any]:
    flight = booking.active_flight
    airline = booking.airline or (flight.airline if flight else None)
    meal_threshold = airline.meal_delay_threshold_min if airline else 90
    hotel_threshold = airline.hotel_delay_threshold_min if airline else 180

    delay = flight.delay_minutes
    status = flight.status
    tier = booking.passenger.loyalty_tier if booking.passenger else "Silver"

    is_currently_disrupted = status in {"DELAYED", "CANCELLED"} or booking.booking_status == "DISRUPTED"
    was_disrupted = is_currently_disrupted or bool(booking.rebooking_history)

    eligible_types: list[str] = []
    meal_amt = 0.0
    hotel_amt = 0.0
    lounge_ok = False

    if not was_disrupted:
        reason = (
            "Your flight is operating normally. Recovery and QR-code food & hotel "
            "vouchers unlock automatically when your flight is delayed or cancelled."
        )
    elif status == "CANCELLED" or delay >= max(hotel_threshold, 240):
        eligible_types = ["MEAL", "HOTEL", "LOUNGE"]
        meal_amt = 1000.0
        hotel_amt = 4500.0
        lounge_ok = True
        reason = (
            "Severe disruption (cancelled or extended delay): QR-code Food, Hotel, "
            "and Lounge vouchers unlocked."
        )
    elif delay >= 120 or delay >= hotel_threshold or (booking.rebooking_history and booking.booking_status == "REBOOKED"):
        eligible_types = ["MEAL", "HOTEL", "LOUNGE"]
        meal_amt = 600.0
        hotel_amt = 3500.0
        lounge_ok = True
        reason = (
            "Disruption recovery compensation authorized (QR-code Food, Hotel & Lounge)."
            if delay < 120
            else f"Delay crossed 2 hours ({delay} min): QR-code Food & Hotel vouchers automatically unlocked."
        )
    elif delay >= meal_threshold:
        eligible_types = ["MEAL"]
        meal_amt = 600.0
        if tier in {"Gold", "Platinum"}:
            eligible_types.append("LOUNGE")
            lounge_ok = True
        reason = (
            f"Delay of {delay} min meets airline policy (>={meal_threshold}m) for Food voucher. "
            "Hotel voucher unlocks automatically once delay crosses 120 minutes."
        )
    else:
        reason = (
            f"Delay is {delay} min (under {meal_threshold} min meal threshold). "
            "QR-code Food & Hotel vouchers unlock automatically when delay crosses 2 hours."
        )

    return {
        "booking_id": booking.id,
        "pnr": booking.pnr,
        "eligible": len(eligible_types) > 0,
        "delay_minutes": delay,
        "flight_status": status,
        "eligible_types": eligible_types,
        "meal_allowance_inr": meal_amt,
        "hotel_allowance_inr": hotel_amt,
        "lounge_eligible": lounge_ok,
        "reason": reason,
    }


def serialize_voucher(voucher: Voucher, pnr: str | None = None) -> dict[str, Any]:
    return {
        "id": voucher.id,
        "voucher_code": voucher.voucher_code,
        "airline_id": voucher.airline_id,
        "booking_id": voucher.booking_id,
        "pnr": pnr or (voucher.booking.pnr if voucher.booking else None),
        "voucher_type": voucher.voucher_type,
        "amount": voucher.amount,
        "currency": voucher.currency,
        "description": voucher.description,
        "qr_payload": voucher.qr_payload,
        "status": voucher.status,
        "issued_at": voucher.issued_at.isoformat(),
        "expires_at": voucher.expires_at.isoformat(),
        "redeemed_at": voucher.redemption.redeemed_at.isoformat() if voucher.redemption else None,
        "merchant_location": voucher.redemption.merchant_location if voucher.redemption else None,
    }


def issue_voucher_for_booking(
    db: Session,
    *,
    booking: PNRBooking,
    voucher_type: str,
    actor: User | None = None,
    actor_id: str | None = None,
    actor_role: str | None = None,
    reason: str | None = None,
    commit: bool = True,
) -> Voucher:
    vtype = voucher_type.upper()
    elig = evaluate_voucher_eligibility(booking)
    if not elig["eligible"] or vtype not in elig["eligible_types"]:
        raise ValueError(
            f"Booking {booking.pnr} is not eligible for a {vtype} voucher ({elig['reason']})."
        )

    existing = (
        db.query(Voucher)
        .filter(
            Voucher.booking_id == booking.id,
            Voucher.voucher_type == vtype,
            Voucher.status == "ISSUED",
        )
        .first()
    )
    if existing:
        return existing

    amount_map = {
        "MEAL": elig["meal_allowance_inr"] or 600.0,
        "HOTEL": elig["hotel_allowance_inr"] or 3500.0,
        "LOUNGE": 1200.0,
    }
    airline_name = booking.airline.name if booking.airline else "Air sync AI"
    desc_map = {
        "MEAL": reason or f"{airline_name} Airport Dining & Refreshment Voucher",
        "HOTEL": reason or f"{airline_name} Partner Hotel Overnight Stay Voucher",
        "LOUNGE": reason or f"{airline_name} Executive Lounge Complimentary Pass",
    }

    code = f"{vtype[:4]}-{booking.pnr}-{uuid.uuid4().hex[:4].upper()}"
    qr_payload = json.dumps(
        {
            "system": "AIRSYNC_AI_SIM",
            "type": "VOUCHER",
            "code": code,
            "pnr": booking.pnr,
            "airline_id": booking.airline_id,
            "voucher_type": vtype,
            "amount": amount_map[vtype],
            "currency": "INR",
        },
        separators=(",", ":"),
    )
    voucher = Voucher(
        voucher_code=code,
        airline_id=booking.airline_id,
        booking_id=booking.id,
        voucher_type=vtype,
        amount=amount_map[vtype],
        currency="INR",
        description=desc_map[vtype],
        qr_payload=qr_payload,
        status="ISSUED",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=36),
    )
    db.add(voucher)
    db.add(
        AuditLog(
            actor_id=actor.id if actor else actor_id,
            actor_role=actor.role if actor else (actor_role or "staff"),
            airline_id=booking.airline_id,
            action="VOUCHER_ISSUED",
            resource_type="voucher",
            resource_id=code,
            details=f"pnr={booking.pnr}, type={vtype}, amount={amount_map[vtype]} INR",
        )
    )
    if commit:
        db.commit()
        db.refresh(voucher)
    else:
        db.flush()
    return voucher


def auto_unlock_disruption_vouchers(
    db: Session,
    *,
    booking: PNRBooking,
    actor_id: str | None = None,
    actor_role: str | None = None,
) -> list[Voucher]:
    """Automatically unlock QR-code food & hotel vouchers when delay crosses 2 hours or flight is cancelled."""
    flight = booking.active_flight
    if not flight:
        return []
    qualifies_food_hotel = flight.status == "CANCELLED" or (
        flight.status == "DELAYED" and flight.delay_minutes >= 120
    )
    if not qualifies_food_hotel:
        return []

    unlocked: list[Voucher] = []
    for vtype in ("MEAL", "HOTEL"):
        already = (
            db.query(Voucher)
            .filter(Voucher.booking_id == booking.id, Voucher.voucher_type == vtype)
            .first()
        )
        if already:
            continue
        reason_label = (
            f"Auto-unlocked: {flight.flight_number} cancelled"
            if flight.status == "CANCELLED"
            else f"Auto-unlocked: {flight.flight_number} delayed {flight.delay_minutes} min (2h+ threshold)"
        )
        v = issue_voucher_for_booking(
            db,
            booking=booking,
            voucher_type=vtype,
            actor_id=actor_id,
            actor_role=actor_role or "staff",
            reason=reason_label,
            commit=False,
        )
        unlocked.append(v)
    return unlocked


def redeem_voucher_by_code(
    db: Session,
    *,
    voucher_code: str,
    merchant_location: str,
    staff_user: User,
) -> Voucher:
    voucher = (
        db.query(Voucher)
        .filter(Voucher.voucher_code == voucher_code.strip().upper())
        .with_for_update()
        .first()
    )
    if not voucher:
        raise ValueError(f"Voucher '{voucher_code}' not found.")
    if staff_user.airline_id and voucher.airline_id != staff_user.airline_id:
        raise PermissionError("Voucher belongs to a different airline.")

    existing_redemption = (
        db.query(VoucherRedemption).filter(VoucherRedemption.voucher_id == voucher.id).first()
    )
    if voucher.status == "REDEEMED" or existing_redemption is not None:
        raise ValueError(f"Voucher '{voucher_code}' has already been redeemed.")
    if voucher.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        voucher.status = "EXPIRED"
        db.commit()
        raise ValueError(f"Voucher '{voucher_code}' is expired.")

    voucher.status = "REDEEMED"
    redemption = VoucherRedemption(
        voucher_id=voucher.id,
        redeemed_by_staff_id=staff_user.id,
        merchant_location=merchant_location,
    )
    db.add(redemption)
    db.add(
        AuditLog(
            actor_id=staff_user.id,
            actor_role=staff_user.role,
            airline_id=staff_user.airline_id,
            action="VOUCHER_REDEEMED",
            resource_type="voucher",
            resource_id=voucher.voucher_code,
            details=f"merchant={merchant_location}",
        )
    )
    db.commit()
    db.refresh(voucher)
    return voucher

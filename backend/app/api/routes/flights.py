"""Airlines, flight status, multi-airline search, seat map, and airport reference routes."""

from __future__ import annotations

from app.core.database import get_db
from app.integrations.oag_client import oag_client
from app.models.entities import Airline, Airport
from app.services.flight_service import (
    get_airport_info,
    get_available_seats_for_flight,
    get_flight_by_id_or_number,
    list_flights,
    serialize_flight,
    unified_flight_search,
)
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

router = APIRouter(tags=["Flights & Airlines"])


@router.get("/airlines")
def get_airlines(db: Session = Depends(get_db)):
    airlines = (
        db.query(Airline)
        .filter(Airline.is_active.is_(True))
        .order_by(Airline.name.asc())
        .all()
    )
    return [
        {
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
        for a in airlines
    ]


@router.get("/flights")
def get_flights(
    origin: str | None = None,
    destination: str | None = None,
    airline_code: str | None = None,
    date: str | None = None,
    db: Session = Depends(get_db),
):
    return list_flights(
        db,
        origin=origin,
        destination=destination,
        airline_code=airline_code,
        date_str=date,
    )


@router.get("/flights/search")
def search_flights(
    origin: str | None = None,
    destination: str | None = None,
    date: str | None = None,
    airline_code: str | None = None,
    passengers: int = 1,
    include_oag: bool = True,
    page: int = 1,
    page_size: int = 25,
    db: Session = Depends(get_db),
):
    """Unified flight search merging OAG schedules and staff-created simulated flights."""
    return unified_flight_search(
        db,
        origin=origin,
        destination=destination,
        date_str=date,
        airline_code=airline_code,
        passengers=passengers,
        include_oag=include_oag,
        page=page,
        page_size=page_size,
    )


@router.get("/flights/{flight_ref}")
def get_flight_detail(flight_ref: str, db: Session = Depends(get_db)):
    flight = get_flight_by_id_or_number(db, flight_ref)
    if not flight:
        raise HTTPException(status_code=404, detail=f"Flight '{flight_ref}' not found.")
    return serialize_flight(flight)


@router.get("/flights/{flight_ref}/seats")
def get_flight_seats(flight_ref: str, db: Session = Depends(get_db)):
    flight = get_flight_by_id_or_number(db, flight_ref)
    if not flight and flight_ref.startswith("oag:"):
        from app.integrations.redis_cache import cache_manager

        offer = cache_manager.get_json(f"oag:offer:{flight_ref}")
        if offer:
            existing = get_flight_by_id_or_number(db, str(offer.get("flight_number") or ""))
            if existing:
                return get_available_seats_for_flight(db, existing.id)
            seat_nums = offer.get("available_seat_numbers") or ["10A", "10C", "12A", "12C", "14A", "14C"]
            return [
                {
                    "id": f"oag-seat-{sn}",
                    "seat_number": sn,
                    "cabin_class": "Economy",
                    "seat_position": "Window" if sn.endswith(("A", "F")) else "Aisle",
                    "is_available": True,
                }
                for sn in seat_nums
            ]
    if not flight:
        raise HTTPException(status_code=404, detail=f"Flight '{flight_ref}' not found.")
    return get_available_seats_for_flight(db, flight.id)


@router.get("/airports")
def list_airports(db: Session = Depends(get_db)):
    airports = db.query(Airport).order_by(Airport.code.asc()).all()
    return [
        {
            "code": a.code,
            "name": a.name,
            "city": a.city,
            "country": a.country,
            "timezone_name": a.timezone_name,
            "terminals": a.terminals,
            "lounges": a.lounges,
            "transfer_desk_location": a.transfer_desk_location,
        }
        for a in airports
    ]


@router.get("/airports/{code}")
def get_airport(code: str, db: Session = Depends(get_db)):
    info = get_airport_info(db, code)
    if not info:
        oag_master = oag_client.get_airport_master_data(code)
        if oag_master:
            return oag_master
        raise HTTPException(status_code=404, detail=f"Airport '{code}' not found.")
    return info


@router.get("/flights/oag/live")
def get_oag_live_flights(
    origin: str,
    destination: str,
    date: str | None = None,
):
    """Query OAG Flight Info & Connections APIs directly (cached & quota-protected)."""
    try:
        instances = oag_client.get_flight_instances(
            origin_code=origin,
            destination_code=destination,
            departure_date=date,
        )
        connections = oag_client.get_connections(
            origin_code=origin,
            destination_code=destination,
            departure_date=date,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    return {
        "origin": origin.upper(),
        "destination": destination.upper(),
        "oag_status": oag_client.check_health(),
        "direct_flights": instances,
        "connecting_routes": connections,
    }


@router.get("/flights/oag/master/airport/{code}")
def get_oag_master_airport(code: str):
    try:
        res = oag_client.get_airport_master_data(code)
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    if not res:
        raise HTTPException(
            status_code=404,
            detail=f"No OAG Master Data found for airport '{code.upper()}' (or OAG key not active).",
        )
    return res


@router.get("/flights/oag/master/carrier/{code}")
def get_oag_master_carrier(code: str):
    try:
        res = oag_client.get_carrier_master_data(code)
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    if not res:
        raise HTTPException(
            status_code=404,
            detail=f"No OAG Master Data found for carrier '{code.upper()}' (or OAG key not active).",
        )
    return res

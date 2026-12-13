"""Idempotent multi-airline reference catalog seeding (Air India, IndiGo, Emirates)."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from app.models.entities import Airline, Airport, Flight, FlightSeat
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def _seat_layout(count: int) -> list[tuple[str, str, str]]:
    positions = [
        ("A", "Window"),
        ("B", "Middle"),
        ("C", "Aisle"),
        ("D", "Aisle"),
        ("E", "Middle"),
        ("F", "Window"),
    ]
    seats: list[tuple[str, str, str]] = []
    row = 10
    idx = 0
    while len(seats) < count:
        col, pos = positions[idx % len(positions)]
        if idx > 0 and idx % len(positions) == 0:
            row += 1
        cabin = "Business" if row == 10 else "Economy"
        seats.append((f"{row}{col}", cabin, pos))
        idx += 1
    return seats


def _deterministic_airline_id(code: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"airsync.airline.{code.upper()}"))


def seed_database(db: Session) -> None:
    """Populate or top up reference airports, participating airlines, flights, and seats idempotently."""
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    airports = [
        Airport(
            code="TRV",
            name="Thiruvananthapuram International Airport",
            city="Thiruvananthapuram",
            country="India",
            timezone_name="Asia/Kolkata",
            terminals="T1 (Domestic), T2 (International)",
            lounges="Air sync AI Executive Lounge (T1 Gate 3), Malabar Lounge (T2)",
            transfer_desk_location="T1 Concourse A, Recovery Desk 2",
        ),
        Airport(
            code="DEL",
            name="Indira Gandhi International Airport",
            city="New Delhi",
            country="India",
            timezone_name="Asia/Kolkata",
            terminals="T1, T2, T3",
            lounges="Encalm Lounge T3, Maharaja Lounge T3",
            transfer_desk_location="T3 Domestic-International Transfer Pier, Counter 7",
        ),
        Airport(
            code="BLR",
            name="Kempegowda International Airport",
            city="Bengaluru",
            country="India",
            timezone_name="Asia/Kolkata",
            terminals="T1, T2",
            lounges="080 Domestic Lounge T2",
            transfer_desk_location="T2 Central Transfer Desk",
        ),
        Airport(
            code="BOM",
            name="Chhatrapati Shivaji Maharaj International Airport",
            city="Mumbai",
            country="India",
            timezone_name="Asia/Kolkata",
            terminals="T1, T2",
            lounges="Adani Lounge T2",
            transfer_desk_location="T2 Level 3 Transfer Hub",
        ),
        Airport(
            code="DXB",
            name="Dubai International Airport",
            city="Dubai",
            country="UAE",
            timezone_name="Asia/Dubai",
            terminals="T1, T2, T3",
            lounges="Emirates Business Lounge Concourse B, Marhaba Lounge",
            transfer_desk_location="Terminal 3 Concourse B Transfer Desk 12",
        ),
    ]
    existing_airports = {a.code for a in db.query(Airport).all()}
    for ap in airports:
        if ap.code not in existing_airports:
            db.add(ap)
    db.flush()

    airline_specs = [
        Airline(
            code="AI",
            id=_deterministic_airline_id("AI"),
            name="Air India",
            alliance="Star Alliance",
            support_phone="+91-1800-180-1407",
            support_email="recovery@airindia.airsync.demo",
            default_terminal="T1",
            meal_delay_threshold_min=90,
            hotel_delay_threshold_min=180,
            allow_interline_rebooking=True,
        ),
        Airline(
            code="6E",
            id=_deterministic_airline_id("6E"),
            name="IndiGo",
            alliance="Independent",
            support_phone="+91-124-617-3838",
            support_email="ops@indigo.airsync.demo",
            default_terminal="T1",
            meal_delay_threshold_min=120,
            hotel_delay_threshold_min=240,
            allow_interline_rebooking=True,
        ),
        Airline(
            code="EK",
            id=_deterministic_airline_id("EK"),
            name="Emirates",
            alliance="Emirates Group",
            support_phone="+971-600-555-555",
            support_email="care@emirates.airsync.demo",
            default_terminal="T2",
            meal_delay_threshold_min=60,
            hotel_delay_threshold_min=180,
            allow_interline_rebooking=True,
        ),
        Airline(
            code="QP",
            id=_deterministic_airline_id("QP"),
            name="Akasa Air",
            alliance="Independent",
            support_phone="+91-9606-112131",
            support_email="care@akasaair.airsync.demo",
            default_terminal="T1",
            meal_delay_threshold_min=120,
            hotel_delay_threshold_min=240,
            allow_interline_rebooking=True,
        ),
        Airline(
            code="SG",
            id=_deterministic_airline_id("SG"),
            name="SpiceJet",
            alliance="Independent",
            support_phone="+91-124-4983410",
            support_email="custrelations@spicejet.airsync.demo",
            default_terminal="T1",
            meal_delay_threshold_min=120,
            hotel_delay_threshold_min=240,
            allow_interline_rebooking=True,
        ),
    ]
    existing_airlines = {a.code: a for a in db.query(Airline).all()}
    for a_spec in airline_specs:
        if a_spec.code not in existing_airlines:
            db.add(a_spec)
            existing_airlines[a_spec.code] = a_spec
    db.flush()
    airlines_by_code = existing_airlines

    flight_specs = [
        # Air India (AI)
        {
            "flight_number": "AI204",
            "airline_code": "AI",
            "origin_code": "TRV",
            "destination_code": "DEL",
            "dep_offset_h": 2,
            "duration_m": 195,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "A4",
            "aircraft_type": "Airbus A321neo",
            "stops": 0,
            "base_fare": 165.0,
            "seat_count": 12,
        },
        {
            "flight_number": "AI509",
            "airline_code": "AI",
            "origin_code": "TRV",
            "destination_code": "DEL",
            "dep_offset_h": 3,
            "duration_m": 190,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "B2",
            "aircraft_type": "Boeing 787-8 Dreamliner",
            "stops": 0,
            "base_fare": 175.0,
            "seat_count": 14,
        },
        {
            "flight_number": "AI405",
            "airline_code": "AI",
            "origin_code": "DEL",
            "destination_code": "DXB",
            "dep_offset_h": 7,
            "duration_m": 225,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T3",
            "gate": "G14",
            "aircraft_type": "Airbus A350-900",
            "stops": 0,
            "base_fare": 290.0,
            "seat_count": 12,
        },
        {
            "flight_number": "AI612",
            "airline_code": "AI",
            "origin_code": "BOM",
            "destination_code": "DEL",
            "dep_offset_h": 4,
            "duration_m": 130,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T2",
            "gate": "D6",
            "aircraft_type": "Airbus A320neo",
            "stops": 0,
            "base_fare": 135.0,
            "seat_count": 10,
        },
        # IndiGo (6E)
        {
            "flight_number": "6E442",
            "airline_code": "6E",
            "origin_code": "TRV",
            "destination_code": "DEL",
            "dep_offset_h": 5,
            "duration_m": 195,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "A8",
            "aircraft_type": "Airbus A320neo",
            "stops": 0,
            "base_fare": 152.0,
            "seat_count": 12,
        },
        {
            "flight_number": "6E809",
            "airline_code": "6E",
            "origin_code": "TRV",
            "destination_code": "BLR",
            "dep_offset_h": 2,
            "duration_m": 75,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "C2",
            "aircraft_type": "ATR 72-600",
            "stops": 0,
            "base_fare": 85.0,
            "seat_count": 12,
        },
        {
            "flight_number": "6E215",
            "airline_code": "6E",
            "origin_code": "BLR",
            "destination_code": "DEL",
            "dep_offset_h": 4,
            "duration_m": 165,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "B5",
            "aircraft_type": "Airbus A321neo",
            "stops": 0,
            "base_fare": 140.0,
            "seat_count": 12,
        },
        {
            "flight_number": "6E531",
            "airline_code": "6E",
            "origin_code": "BOM",
            "destination_code": "DEL",
            "dep_offset_h": 5,
            "duration_m": 135,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "D9",
            "aircraft_type": "Airbus A320neo",
            "stops": 0,
            "base_fare": 128.0,
            "seat_count": 12,
        },
        # Emirates (EK)
        {
            "flight_number": "EK521",
            "airline_code": "EK",
            "origin_code": "TRV",
            "destination_code": "DXB",
            "dep_offset_h": 3,
            "duration_m": 255,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T2",
            "gate": "E1",
            "aircraft_type": "Boeing 777-300ER",
            "stops": 0,
            "base_fare": 340.0,
            "seat_count": 14,
        },
        {
            "flight_number": "EK523",
            "airline_code": "EK",
            "origin_code": "TRV",
            "destination_code": "DXB",
            "dep_offset_h": 6,
            "duration_m": 250,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T2",
            "gate": "E3",
            "aircraft_type": "Boeing 777-300ER",
            "stops": 0,
            "base_fare": 355.0,
            "seat_count": 14,
        },
        {
            "flight_number": "EK511",
            "airline_code": "EK",
            "origin_code": "DEL",
            "destination_code": "DXB",
            "dep_offset_h": 5,
            "duration_m": 225,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T3",
            "gate": "G18",
            "aircraft_type": "Airbus A380-800",
            "stops": 0,
            "base_fare": 325.0,
            "seat_count": 14,
        },
        # Akasa Air (QP)
        {
            "flight_number": "QP1401",
            "airline_code": "QP",
            "origin_code": "BLR",
            "destination_code": "DEL",
            "dep_offset_h": 2,
            "duration_m": 165,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "C2",
            "aircraft_type": "Boeing 737 MAX 8",
            "stops": 0,
            "base_fare": 145.0,
            "seat_count": 12,
        },
        {
            "flight_number": "QP1409",
            "airline_code": "QP",
            "origin_code": "BOM",
            "destination_code": "DEL",
            "dep_offset_h": 4,
            "duration_m": 135,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "C5",
            "aircraft_type": "Boeing 737 MAX 8",
            "stops": 0,
            "base_fare": 138.0,
            "seat_count": 12,
        },
        # SpiceJet (SG)
        {
            "flight_number": "SG8151",
            "airline_code": "SG",
            "origin_code": "BOM",
            "destination_code": "DEL",
            "dep_offset_h": 3,
            "duration_m": 140,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "D1",
            "aircraft_type": "Boeing 737-800",
            "stops": 0,
            "base_fare": 132.0,
            "seat_count": 12,
        },
        {
            "flight_number": "SG8703",
            "airline_code": "SG",
            "origin_code": "TRV",
            "destination_code": "DEL",
            "dep_offset_h": 5,
            "duration_m": 195,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "terminal": "T1",
            "gate": "D4",
            "aircraft_type": "Boeing 737-800",
            "stops": 0,
            "base_fare": 142.0,
            "seat_count": 12,
        },
    ]

    existing_flights = {f.flight_number for f in db.query(Flight).all()}
    for spec in flight_specs:
        if spec["flight_number"] in existing_flights:
            continue
        airline = airlines_by_code[spec["airline_code"]]
        sched_dep = now + timedelta(hours=spec["dep_offset_h"])
        sched_arr = sched_dep + timedelta(minutes=spec["duration_m"])
        delay = spec["delay_minutes"]
        est_dep = sched_dep + timedelta(minutes=delay)
        est_arr = sched_arr + timedelta(minutes=delay)

        flight = Flight(
            flight_number=spec["flight_number"],
            airline_code=airline.code,
            airline_id=airline.id,
            origin_code=spec["origin_code"],
            destination_code=spec["destination_code"],
            scheduled_departure=sched_dep,
            scheduled_arrival=sched_arr,
            estimated_departure=est_dep,
            estimated_arrival=est_arr,
            status=spec["status"],
            boarding_status="NOT_STARTED",
            delay_minutes=delay,
            terminal=spec["terminal"],
            gate=spec["gate"],
            aircraft_type=spec["aircraft_type"],
            stops=spec["stops"],
            base_fare=spec["base_fare"],
            total_seats=spec["seat_count"],
            available_seats=spec["seat_count"],
        )
        db.add(flight)
        db.flush()

        for seat_num, cabin, pos in _seat_layout(spec["seat_count"]):
            db.add(
                FlightSeat(
                    flight_id=flight.id,
                    seat_number=seat_num,
                    cabin_class=cabin,
                    seat_position=pos,
                    is_available=True,
                )
            )

    db.commit()
    logger.info("Seeded multi-airline reference catalog (Air India, IndiGo, Emirates).")

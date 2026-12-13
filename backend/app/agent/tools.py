"""Authoritative backend tool suite for the Air sync AI LangGraph agent."""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

from app.core.database import db_manager
from app.integrations.oag_client import oag_client
from app.models.entities import PassengerProfile, PNRBooking, User
from app.monitoring.metrics import metrics_recorder
from app.services.baggage_service import get_baggage_record
from app.services.booking_service import (
    execute_atomic_rebooking,
    get_authorized_booking,
    get_bookings_for_user,
    serialize_booking_detail,
)
from app.services.flight_service import (
    calculate_connection_risk,
    get_airport_info,
    get_available_seats_for_flight,
    get_flight_by_id_or_number,
    search_alternative_flights,
    serialize_flight,
)
from app.services.rag_service import record_rag_audit_log, retrieve_policy_context
from app.services.voucher_service import (
    evaluate_voucher_eligibility,
    issue_voucher_for_booking,
    serialize_voucher,
)
from langchain_core.tools import tool
from sqlalchemy.orm import Session, joinedload

logger = logging.getLogger(__name__)


class AgentBackendToolbox:
    """Binds all 12 required tools to the live SQLAlchemy/MongoDB/SOAP backend."""

    def __init__(
        self,
        db: Session,
        user: User,
        event_sink: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.db = db
        self.user = user
        self.user_id = user.id
        self.user_role = user.role
        self.event_sink = event_sink

    def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.event_sink is not None:
            try:
                self.event_sink(event_type, payload)
            except Exception as exc:
                logger.debug("SSE event sink skipped %s (%s)", event_type, exc)

    @contextmanager
    def scoped_thread_session(self) -> Generator[AgentBackendToolbox, None, None]:
        """Provide an isolated SQLAlchemy session per worker thread for safe parallel execution."""
        if db_manager.SessionLocal is None:
            yield self
            return
        thread_db = db_manager.SessionLocal()
        try:
            fresh_user = thread_db.query(User).filter(User.id == self.user_id).first() or self.user
            yield AgentBackendToolbox(thread_db, fresh_user, event_sink=self.event_sink)
        finally:
            thread_db.close()

    def _trace(self, traces: list[dict[str, Any]], name: str, args: dict[str, Any], summary: str) -> None:
        metrics_recorder.record_agent_tool(name, True)
        traces.append({"tool": name, "args": args, "result_summary": summary})

    def get_passenger_bookings_summary(self) -> list[dict[str, Any]]:
        bookings = get_bookings_for_user(self.db, self.user)
        return [
            {
                "booking_id": b.id,
                "pnr": b.pnr,
                "airline_code": b.airline.code if b.airline else b.active_flight.airline_code,
                "airline_name": b.airline.name if b.airline else b.active_flight.airline_code,
                "flight_number": b.active_flight.flight_number,
                "route": f"{b.active_flight.origin_code}->{b.active_flight.destination_code}",
                "status": b.active_flight.status,
            }
            for b in bookings
        ]

    def try_get_passenger_booking(
        self, booking_id: str | None = None, hint_message: str = ""
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        summary = self.get_passenger_bookings_summary()
        if booking_id:
            booking = get_authorized_booking(self.db, self.user, booking_id)
            return serialize_booking_detail(self.db, booking), summary

        bookings = get_bookings_for_user(self.db, self.user)
        if not bookings:
            return None, []

        # Match explicit PNR, flight number, or airline name if user has multiple trips
        msg_low = (hint_message or "").lower()
        chosen = bookings[0]
        if len(bookings) > 1 and msg_low:
            for b in bookings:
                fn = b.active_flight.flight_number.lower()
                pnr = b.pnr.lower()
                ac = (b.airline.code if b.airline else b.active_flight.airline_code).lower()
                an = (b.airline.name if b.airline else "").lower()
                if (
                    pnr in msg_low
                    or fn in msg_low
                    or (an and an in msg_low)
                    or f" {ac} " in f" {msg_low} "
                ):
                    chosen = b
                    break
        return serialize_booking_detail(self.db, chosen), summary

    def get_passenger_booking(self, booking_id: str | None = None) -> dict[str, Any]:
        if booking_id:
            booking = get_authorized_booking(self.db, self.user, booking_id)
        else:
            bookings = get_bookings_for_user(self.db, self.user)
            if not bookings:
                raise ValueError("No bookings found for passenger.")
            booking = bookings[0]
        return serialize_booking_detail(self.db, booking)

    def get_flight_status(self, flight_ref: str) -> dict[str, Any]:
        flight = get_flight_by_id_or_number(self.db, flight_ref)
        if not flight:
            raise ValueError(f"Flight '{flight_ref}' not found.")
        return serialize_flight(flight)

    def get_affected_passengers(self, flight_number: str | None = None) -> list[dict[str, Any]]:
        if self.user.role != "staff" or not self.user.airline_id:
            return []
        q = (
            self.db.query(PNRBooking)
            .options(
                joinedload(PNRBooking.passenger).joinedload(PassengerProfile.user),
                joinedload(PNRBooking.active_flight),
            )
            .filter(PNRBooking.airline_id == self.user.airline_id)
        )
        rows = q.all()
        out = []
        for b in rows:
            if flight_number and b.active_flight.flight_number != flight_number.upper():
                continue
            if b.booking_status == "DISRUPTED" or b.active_flight.status in {"DELAYED", "CANCELLED"}:
                out.append(
                    {
                        "pnr": b.pnr,
                        "passenger_name": b.passenger.user.full_name,
                        "flight_number": b.active_flight.flight_number,
                        "status": b.active_flight.status,
                        "delay_minutes": b.active_flight.delay_minutes,
                    }
                )
        return out

    def search_alternative_flights(self, booking_id: str) -> list[dict[str, Any]]:
        booking = get_authorized_booking(self.db, self.user, booking_id)
        return search_alternative_flights(self.db, booking)

    def get_available_seats(self, flight_ref: str) -> list[dict[str, Any]]:
        flight = get_flight_by_id_or_number(self.db, flight_ref)
        if not flight:
            # Allow seat lookup for unmaterialized OAG live offers
            return [
                {"seat_number": s, "cabin_class": "Economy", "is_available": True}
                for s in ("12A", "12C", "14A", "14C")
            ]
        return [s for s in get_available_seats_for_flight(self.db, flight.id) if s["is_available"]]

    def search_near_flights(
        self,
        origin_code: str,
        destination_code: str,
        departure_date: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch live nearest flights and connections via OAG APIs for any route."""
        return oag_client.search_near_flights(
            origin_code=origin_code,
            destination_code=destination_code,
            departure_date=departure_date,
        )

    def get_oag_master_data(
        self, airport_code: str, carrier_code: str | None = None
    ) -> dict[str, Any]:
        """Fetch official airport & carrier reference metadata from OAG Master Data API."""
        out: dict[str, Any] = {}
        ap = oag_client.get_airport_master_data(airport_code)
        if ap:
            out["airport"] = ap["record"]
        if carrier_code:
            cr = oag_client.get_carrier_master_data(carrier_code)
            if cr:
                out["carrier"] = cr["record"]
        return out

    def calculate_connection_risk(self, booking_id: str) -> dict[str, Any] | None:
        booking = get_authorized_booking(self.db, self.user, booking_id)
        return calculate_connection_risk(booking)

    def check_voucher_eligibility(self, booking_id: str) -> dict[str, Any]:
        booking = get_authorized_booking(self.db, self.user, booking_id)
        return evaluate_voucher_eligibility(booking)

    def get_baggage_status(self, baggage_tag: str) -> dict[str, Any]:
        return get_baggage_record(self.db, baggage_tag)

    def get_rebooking_history(self, booking_id: str) -> list[dict[str, Any]]:
        detail = self.get_passenger_booking(booking_id)
        return detail.get("rebooking_history", [])

    def rebook_flight(
        self,
        *,
        booking_id: str,
        target_flight_ref: str,
        seat_number: str | None = None,
        reason: str = "AI Assistant confirmed recovery rebooking",
    ) -> dict[str, Any]:
        booking = get_authorized_booking(self.db, self.user, booking_id)
        return execute_atomic_rebooking(
            self.db,
            booking=booking,
            target_flight_ref=target_flight_ref,
            requested_seat=seat_number,
            reason=reason,
            actor=self.user,
            initiated_by="ai_agent",
        )

    def issue_voucher(self, *, booking_id: str, voucher_type: str = "MEAL") -> dict[str, Any]:
        booking = get_authorized_booking(self.db, self.user, booking_id)
        voucher = issue_voucher_for_booking(
            self.db,
            booking=booking,
            voucher_type=voucher_type,
            actor=self.user,
            reason="Issued by Air sync AI Assistant",
        )
        return serialize_voucher(voucher, booking.pnr)

    def get_airport_information(self, airport_code: str) -> dict[str, Any] | None:
        return get_airport_info(self.db, airport_code)

    def search_airline_policies(
        self,
        *,
        query: str,
        booked_airline_code: str | None,
        intent: str,
    ) -> dict[str, Any]:
        return retrieve_policy_context(
            self.db,
            query=query,
            booked_airline_code=booked_airline_code,
            intent=intent,
        )

    def record_rag_audit(
        self,
        *,
        airline_id: str | None,
        pnr: str | None,
        knowledge_scope: str,
        policy_sources: list[dict[str, Any]],
    ) -> None:
        record_rag_audit_log(
            self.db,
            user_id=self.user.id,
            user_role=self.user.role,
            airline_id=airline_id,
            pnr=pnr,
            knowledge_scope=knowledge_scope,
            policy_sources=policy_sources,
        )

    def as_langchain_tools(self) -> list[Any]:
        """Expose LangChain-compatible tool definitions for LLM tool-calling inspection."""
        tb = self

        @tool
        def get_passenger_booking(booking_id: str = "") -> dict[str, Any]:
            """Retrieve the active passenger booking, PNR, flight, seat, and baggage tag."""
            return tb.get_passenger_booking(booking_id or None)

        @tool
        def get_flight_status(flight_number: str) -> dict[str, Any]:
            """Get authoritative live flight status, gate, terminal, and delay minutes."""
            return tb.get_flight_status(flight_number)

        @tool
        def get_affected_passengers(flight_number: str = "") -> list[dict[str, Any]]:
            """List passengers affected by flight delays or cancellations (staff role)."""
            return tb.get_affected_passengers(flight_number or None)

        @tool
        def search_alternative_flights(booking_id: str) -> list[dict[str, Any]]:
            """Search available alternative flights on the passenger's route with scores."""
            return tb.search_alternative_flights(booking_id)

        @tool
        def get_available_seats(flight_number: str) -> list[dict[str, Any]]:
            """Retrieve open seats on a target flight."""
            return tb.get_available_seats(flight_number)

        @tool
        def calculate_connection_risk(booking_id: str) -> dict[str, Any] | None:
            """Evaluate onward connecting flight layover and missed-connection risk."""
            return tb.calculate_connection_risk(booking_id)

        @tool
        def check_voucher_eligibility(booking_id: str) -> dict[str, Any]:
            """Check passenger meal, hotel, and lounge voucher eligibility."""
            return tb.check_voucher_eligibility(booking_id)

        @tool
        def get_baggage_status(baggage_tag: str) -> dict[str, Any]:
            """Retrieve MongoDB baggage tracking events and current transfer stage."""
            return tb.get_baggage_status(baggage_tag)

        @tool
        def get_rebooking_history(booking_id: str) -> list[dict[str, Any]]:
            """Retrieve prior rebooking and legacy reservation sync records."""
            return tb.get_rebooking_history(booking_id)

        @tool
        def rebook_flight(booking_id: str, target_flight_number: str, seat_number: str = "") -> dict[str, Any]:
            """Rebook passenger onto an approved alternative flight and sync legacy SOAP."""
            return tb.rebook_flight(
                booking_id=booking_id,
                target_flight_ref=target_flight_number,
                seat_number=seat_number or None,
            )

        @tool
        def issue_voucher(booking_id: str, voucher_type: str = "MEAL") -> dict[str, Any]:
            """Issue an eligible MEAL, HOTEL, or LOUNGE digital voucher."""
            return tb.issue_voucher(booking_id=booking_id, voucher_type=voucher_type)

        @tool
        def get_airport_information(airport_code: str) -> dict[str, Any] | None:
            """Get airport terminal, lounge, and transfer desk information."""
            return tb.get_airport_information(airport_code)

        @tool
        def search_near_flights(
            origin_code: str, destination_code: str, departure_date: str = ""
        ) -> list[dict[str, Any]]:
            """Fetch live nearest direct flights and connecting routes from OAG APIs."""
            return tb.search_near_flights(
                origin_code=origin_code,
                destination_code=destination_code,
                departure_date=departure_date or None,
            )

        @tool
        def get_oag_master_data(
            airport_code: str, carrier_code: str = ""
        ) -> dict[str, Any]:
            """Fetch airport terminals, country, and carrier details from OAG Master Data."""
            return tb.get_oag_master_data(
                airport_code=airport_code,
                carrier_code=carrier_code or None,
            )

        @tool
        def search_airline_policies(query: str, booked_airline_code: str = "") -> dict[str, Any]:
            """Retrieve active airline-specific and regulatory policy chunks from pgvector."""
            return tb.search_airline_policies(
                query=query,
                booked_airline_code=booked_airline_code or None,
                intent="POLICY_INQUIRY",
            )

        return [
            get_passenger_booking,
            get_flight_status,
            get_affected_passengers,
            search_alternative_flights,
            get_available_seats,
            calculate_connection_risk,
            check_voucher_eligibility,
            get_baggage_status,
            get_rebooking_history,
            rebook_flight,
            issue_voucher,
            get_airport_information,
            search_near_flights,
            get_oag_master_data,
            search_airline_policies,
        ]

"""Authoritative multi-airline relational SQLAlchemy models for Air sync AI."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.core.database import Base
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Airline(Base):
    __tablename__ = "airlines"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    id: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False, index=True, default=new_uuid
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    alliance: Mapped[str] = mapped_column(String(64), default="Independent")
    support_phone: Mapped[str] = mapped_column(String(32), default="+91-1800-180-1407")
    support_email: Mapped[str] = mapped_column(String(120), default="support@airsync.demo")
    default_terminal: Mapped[str] = mapped_column(String(16), default="T1")
    meal_delay_threshold_min: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    hotel_delay_threshold_min: Mapped[int] = mapped_column(Integer, default=180, nullable=False)
    allow_interline_rebooking: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="passenger")
    airline_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    airline: Mapped[Airline | None] = relationship()
    passenger_profile: Mapped[PassengerProfile | None] = relationship(
        back_populates="user", uselist=False
    )


class PassengerProfile(Base):
    __tablename__ = "passenger_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    loyalty_tier: Mapped[str] = mapped_column(String(32), default="Silver", nullable=False)
    frequent_flyer_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    phone: Mapped[str] = mapped_column(String(32), default="+91-9876543210")
    preferred_seat_type: Mapped[str] = mapped_column(String(24), default="Window")
    meal_preference: Mapped[str] = mapped_column(String(32), default="Standard")

    user: Mapped[User] = relationship(back_populates="passenger_profile")
    bookings: Mapped[list[PNRBooking]] = relationship(back_populates="passenger")


class Airport(Base):
    __tablename__ = "airports"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    country: Mapped[str] = mapped_column(String(80), nullable=False)
    timezone_name: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    terminals: Mapped[str] = mapped_column(String(80), default="T1, T2")
    lounges: Mapped[str] = mapped_column(String(255), default="Air sync AI Executive Lounge")
    transfer_desk_location: Mapped[str] = mapped_column(
        String(255), default="Terminal 1 Concourse B, Desk 4"
    )


class Flight(Base):
    __tablename__ = "flights"
    __table_args__ = (
        Index("ix_flights_route_time", "origin_code", "destination_code", "scheduled_departure"),
        Index("ix_flights_airline_status", "airline_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    flight_number: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    airline_code: Mapped[str] = mapped_column(
        String(8), ForeignKey("airlines.code"), nullable=False
    )
    airline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=False, index=True
    )
    origin_code: Mapped[str] = mapped_column(
        String(8), ForeignKey("airports.code"), nullable=False
    )
    destination_code: Mapped[str] = mapped_column(
        String(8), ForeignKey("airports.code"), nullable=False
    )
    scheduled_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    estimated_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    estimated_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="ON_TIME", nullable=False, index=True
    )  # ON_TIME, BOARDING, DEPARTED, LANDED, DELAYED, CANCELLED
    boarding_status: Mapped[str] = mapped_column(
        String(24), default="NOT_STARTED", nullable=False
    )  # NOT_STARTED, BOARDING, FINAL_CALL, GATE_CLOSED, DEPARTED, LANDED
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    disruption_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    terminal: Mapped[str] = mapped_column(String(16), default="T1")
    gate: Mapped[str] = mapped_column(String(16), default="A4")
    aircraft_type: Mapped[str] = mapped_column(String(48), default="Airbus A321neo")
    stops: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    base_fare: Mapped[float] = mapped_column(Float, default=145.0, nullable=False)
    total_seats: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    available_seats: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    data_source: Mapped[str] = mapped_column(String(32), default="SYNTHETIC_DB", nullable=False)

    airline: Mapped[Airline] = relationship(foreign_keys=[airline_id])
    origin: Mapped[Airport] = relationship(foreign_keys=[origin_code])
    destination: Mapped[Airport] = relationship(foreign_keys=[destination_code])
    seats: Mapped[list[FlightSeat]] = relationship(
        back_populates="flight", cascade="all, delete-orphan"
    )


class FlightSeat(Base):
    __tablename__ = "flight_seats"
    __table_args__ = (
        UniqueConstraint("flight_id", "seat_number", name="uq_flight_seat_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    flight_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("flights.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seat_number: Mapped[str] = mapped_column(String(8), nullable=False)
    cabin_class: Mapped[str] = mapped_column(String(24), default="Economy")
    seat_position: Mapped[str] = mapped_column(String(16), default="Window")
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    flight: Mapped[Flight] = relationship(back_populates="seats")


class PNRBooking(Base):
    __tablename__ = "pnr_bookings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    pnr: Mapped[str] = mapped_column(String(12), unique=True, nullable=False, index=True)
    airline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=False, index=True
    )
    passenger_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("passenger_profiles.id"), nullable=False, index=True
    )
    active_flight_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("flights.id"), nullable=False, index=True
    )
    connecting_flight_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("flights.id"), nullable=True
    )
    seat_number: Mapped[str] = mapped_column(String(8), nullable=False)
    cabin_class: Mapped[str] = mapped_column(String(24), default="Economy")
    booking_status: Mapped[str] = mapped_column(
        String(24), default="CONFIRMED", nullable=False
    )  # CONFIRMED, DISRUPTED, REBOOKED, CANCELLED
    checkin_status: Mapped[str] = mapped_column(
        String(24), default="NOT_CHECKED_IN", nullable=False
    )  # NOT_CHECKED_IN, CHECKED_IN
    boarding_status: Mapped[str] = mapped_column(
        String(24), default="NOT_BOARDED", nullable=False
    )  # NOT_BOARDED, BOARDED
    recovery_status: Mapped[str] = mapped_column(
        String(24), default="NONE", nullable=False
    )  # NONE, OFFERED, ACCEPTED, REBOOKED, DECLINED
    baggage_tag: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    legacy_record_locator: Mapped[str] = mapped_column(String(24), nullable=False)
    fare_paid: Mapped[float] = mapped_column(Float, default=165.0)
    booked_flight_source: Mapped[str] = mapped_column(String(32), default="STAFF_CREATED", nullable=False)
    booked_fare_source: Mapped[str] = mapped_column(String(32), default="SIMULATED_FARE", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    airline: Mapped[Airline] = relationship()
    passenger: Mapped[PassengerProfile] = relationship(back_populates="bookings")
    active_flight: Mapped[Flight] = relationship(foreign_keys=[active_flight_id])
    connecting_flight: Mapped[Flight | None] = relationship(foreign_keys=[connecting_flight_id])
    boarding_passes: Mapped[list[BoardingPass]] = relationship(back_populates="booking")
    rebooking_history: Mapped[list[RebookingHistory]] = relationship(back_populates="booking")
    vouchers: Mapped[list[Voucher]] = relationship(back_populates="booking")
    recovery_offers: Mapped[list[RecoveryOffer]] = relationship(
        back_populates="booking", cascade="all, delete-orphan"
    )


class BoardingPass(Base):
    __tablename__ = "boarding_passes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pnr_bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    flight_id: Mapped[str] = mapped_column(String(36), ForeignKey("flights.id"), nullable=False)
    seat_number: Mapped[str] = mapped_column(String(8), nullable=False)
    boarding_group: Mapped[str] = mapped_column(String(8), default="Group B")
    boarding_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    qr_payload: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    booking: Mapped[PNRBooking] = relationship(back_populates="boarding_passes")
    flight: Mapped[Flight] = relationship()


class RebookingHistory(Base):
    __tablename__ = "rebooking_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pnr_bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    airline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=False, index=True
    )
    from_flight_number: Mapped[str] = mapped_column(String(16), nullable=False)
    to_flight_number: Mapped[str] = mapped_column(String(16), nullable=False)
    from_seat: Mapped[str] = mapped_column(String(8), nullable=False)
    to_seat: Mapped[str] = mapped_column(String(8), nullable=False)
    fare_difference: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str] = mapped_column(String(255), default="Disruption recovery")
    initiated_by: Mapped[str] = mapped_column(String(32), default="passenger")
    legacy_sync_status: Mapped[str] = mapped_column(String(32), default="SYNCED")
    legacy_confirmation_code: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    booking: Mapped[PNRBooking] = relationship(back_populates="rebooking_history")


class Voucher(Base):
    __tablename__ = "vouchers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    voucher_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    airline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=False, index=True
    )
    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pnr_bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    voucher_type: Mapped[str] = mapped_column(String(24), nullable=False)  # MEAL, HOTEL, LOUNGE
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    qr_payload: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="ISSUED", nullable=False
    )  # ISSUED, REDEEMED, EXPIRED
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    booking: Mapped[PNRBooking] = relationship(back_populates="vouchers")
    redemption: Mapped[VoucherRedemption | None] = relationship(
        back_populates="voucher", uselist=False
    )


class VoucherRedemption(Base):
    __tablename__ = "voucher_redemptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    voucher_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("vouchers.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    redeemed_by_staff_id: Mapped[str] = mapped_column(String(36), nullable=False)
    merchant_location: Mapped[str] = mapped_column(String(120), nullable=False)
    redeemed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    voucher: Mapped[Voucher] = relationship(back_populates="redemption")


class DisruptionEvent(Base):
    __tablename__ = "disruption_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    airline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=False, index=True
    )
    flight_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("flights.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)  # DELAYED, CANCELLED, GATE_CHANGE
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), default="")
    affected_bookings_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recovery_triggered: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_staff_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    flight: Mapped[Flight] = relationship()


class RecoveryOffer(Base):
    __tablename__ = "recovery_offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    airline_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=False, index=True
    )
    disruption_event_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("disruption_events.id", ondelete="SET NULL"), nullable=True
    )
    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pnr_bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_flight_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    target_flight_number: Mapped[str] = mapped_column(String(16), nullable=False)
    target_airline_code: Mapped[str] = mapped_column(String(8), nullable=False)
    target_airline_name: Mapped[str] = mapped_column(String(120), nullable=False)
    strategy: Mapped[str] = mapped_column(String(24), nullable=False)  # FASTEST, BALANCED, FLEXIBLE
    departure_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    arrival_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delay_relative_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=180, nullable=False)
    connection_details: Mapped[str] = mapped_column(String(255), default="Nonstop")
    seats_available: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    recovery_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    included_vouchers: Mapped[str] = mapped_column(String(120), default="")
    suitability_score: Mapped[int] = mapped_column(Integer, default=85, nullable=False)
    recommendation_reason: Mapped[str] = mapped_column(String(255), default="")
    data_source: Mapped[str] = mapped_column(String(32), default="SYNTHETIC_DB")
    status: Mapped[str] = mapped_column(
        String(24), default="PENDING", nullable=False
    )  # PENDING, ACCEPTED, DECLINED, EXPIRED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    booking: Mapped[PNRBooking] = relationship(back_populates="recovery_offers")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    airline_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=True, index=True
    )
    booking_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    flight_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    audience: Mapped[str] = mapped_column(String(24), default="PASSENGER", nullable=False)
    notification_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    airline_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AirlinePolicyDocument(Base):
    __tablename__ = "airline_policy_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    airline_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=True, index=True
    )
    airline_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(
        String(24), default="AIRLINE", nullable=False, index=True
    )  # AIRLINE, REGULATORY
    document_name: Mapped[str] = mapped_column(String(200), nullable=False)
    policy_category: Mapped[str] = mapped_column(
        String(40), default="GENERAL", nullable=False, index=True
    )  # DELAY, CANCELLATION, REFUND, REBOOKING, VOUCHER_BENEFITS, BAGGAGE, SPECIAL_ASSISTANCE, GENERAL, REGULATORY_DGCA
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    effective_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    storage_provider: Mapped[str] = mapped_column(
        String(32), default="local_storage", nullable=False
    )  # supabase_storage, local_storage
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uploaded_by_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processing_status: Mapped[str] = mapped_column(
        String(24), default="PENDING", nullable=False
    )  # PENDING, PROCESSING, COMPLETED, FAILED
    lifecycle_status: Mapped[str] = mapped_column(
        String(24), default="DRAFT", nullable=False
    )  # DRAFT, ACTIVE, ARCHIVED, FAILED
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    airline: Mapped[Airline | None] = relationship()
    chunks: Mapped[list[AirlinePolicyChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    jobs: Mapped[list[PolicyProcessingJob]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index(
            "ix_policy_docs_airline_active_cat",
            "airline_id",
            "scope",
            "policy_category",
            "is_active",
        ),
    )


class AirlinePolicyChunk(Base):
    __tablename__ = "airline_policy_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("airline_policy_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    airline_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("airlines.id"), nullable=True, index=True
    )
    airline_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(24), default="AIRLINE", nullable=False, index=True)
    policy_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    policy_category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    effective_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_document_name: Mapped[str] = mapped_column(String(200), nullable=False)
    section_heading: Mapped[str] = mapped_column(String(255), default="General Policy", nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    page_range: Mapped[str] = mapped_column(String(32), default="1", nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(1024).with_variant(JSON(), "sqlite"), nullable=False
    )
    embedding_model: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped[AirlinePolicyDocument] = relationship(back_populates="chunks")

    __table_args__ = (
        Index(
            "ix_policy_chunks_retrieval",
            "airline_id",
            "scope",
            "is_active",
            "policy_version",
        ),
        Index(
            "ix_policy_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class PolicyProcessingJob(Base):
    __tablename__ = "policy_processing_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("airline_policy_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    airline_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    extraction_status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    chunking_status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    embedding_status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    indexing_status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    total_chunks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedded_chunks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    document: Mapped[AirlinePolicyDocument] = relationship(back_populates="jobs")

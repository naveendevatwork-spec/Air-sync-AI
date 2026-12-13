"""Authentication, user identity, and passenger profile routes."""

from __future__ import annotations

import uuid

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.models.entities import Airline, PassengerProfile, User
from app.schemas.schemas import (
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    TokenResponse,
    UserSummary,
)
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _user_summary(user: User) -> UserSummary:
    profile = user.passenger_profile
    airline = user.airline
    return UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        airline_id=user.airline_id,
        airline_code=airline.code if airline else None,
        airline_name=airline.name if airline else None,
        loyalty_tier=profile.loyalty_tier if profile else None,
        frequent_flyer_number=profile.frequent_flyer_number if profile else None,
        phone=profile.phone if profile else None,
        preferred_seat_type=profile.preferred_seat_type if profile else None,
        meal_preference=profile.meal_preference if profile else None,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    airline: Airline | None = None
    if payload.role == "staff":
        if payload.airline_id:
            airline = db.query(Airline).filter(Airline.id == payload.airline_id).first()
        elif payload.airline_code:
            airline = db.query(Airline).filter(Airline.code == payload.airline_code.upper()).first()
        if not airline or not airline.is_active:
            raise HTTPException(
                status_code=400,
                detail="Staff registration requires selecting a valid participating airline.",
            )

    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        airline_id=airline.id if airline else None,
    )
    db.add(user)
    db.flush()

    if payload.role == "passenger":
        db.add(
            PassengerProfile(
                user_id=user.id,
                loyalty_tier="Silver",
                frequent_flyer_number=f"AS-FF-{uuid.uuid4().hex[:6].upper()}",
                phone=payload.phone,
            )
        )
    db.commit()
    hydrated = (
        db.query(User)
        .options(joinedload(User.airline), joinedload(User.passenger_profile))
        .filter(User.id == user.id)
        .first()
    ) or user

    extra = {"email": hydrated.email}
    if hydrated.airline_id:
        extra["airline_id"] = hydrated.airline_id
    token = create_access_token(hydrated.id, hydrated.role, extra)
    return TokenResponse(access_token=token, user=_user_summary(hydrated))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .options(joinedload(User.airline), joinedload(User.passenger_profile))
        .filter(User.email == payload.email.lower())
        .first()
    )
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled.")

    extra = {"email": user.email}
    if user.airline_id:
        extra["airline_id"] = user.airline_id
    token = create_access_token(user.id, user.role, extra)
    return TokenResponse(access_token=token, user=_user_summary(user))


@router.get("/me", response_model=UserSummary)
def me(current_user: User = Depends(get_current_user)):
    return _user_summary(current_user)


@router.patch("/profile", response_model=UserSummary)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if current_user.passenger_profile:
        prof = current_user.passenger_profile
        if payload.phone is not None:
            prof.phone = payload.phone.strip()
        if payload.preferred_seat_type is not None:
            prof.preferred_seat_type = payload.preferred_seat_type
        if payload.meal_preference is not None:
            prof.meal_preference = payload.meal_preference.strip()
    db.commit()
    db.refresh(current_user)
    return _user_summary(current_user)

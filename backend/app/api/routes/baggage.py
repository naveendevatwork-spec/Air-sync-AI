"""Passenger baggage tracking route backed by MongoDB."""

from __future__ import annotations

from app.core.database import get_db
from app.core.security import get_current_user
from app.integrations.mongodb_store import BaggageStoreUnavailableError
from app.models.entities import PNRBooking, User
from app.services.baggage_service import get_baggage_record
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

router = APIRouter(prefix="/baggage", tags=["Baggage Tracking"])


@router.get("/{baggage_tag}")
def track_baggage(
    baggage_tag: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    booking = (
        db.query(PNRBooking)
        .filter(PNRBooking.baggage_tag == baggage_tag.strip().upper())
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail=f"Baggage tag '{baggage_tag}' not found.")
    if current_user.role != "staff" and booking.passenger.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to view this baggage tag.")
    try:
        return get_baggage_record(db, baggage_tag)
    except BaggageStoreUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Cloud baggage store unavailable: {exc}",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

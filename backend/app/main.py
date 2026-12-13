"""FastAPI application entrypoint for Air sync AI."""

from __future__ import annotations

from contextlib import asynccontextmanager

from app.api.routes import agent, auth, baggage, bookings, flights, monitoring, ops, policies
from app.core.config import get_settings
from app.core.database import Base, db_manager
from app.core.seed import seed_database
from app.integrations.kafka_bus import event_bus
from app.integrations.websocket_hub import ws_hub
from app.middleware.observability import RateLimitAndObservabilityMiddleware
from app.workers.event_worker import register_event_workers
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

settings = get_settings()


def _ensure_flight_data_source_column() -> None:
    if db_manager.engine is None:
        return
    with db_manager.engine.connect() as conn:
        if db_manager.engine.dialect.name == "sqlite":
            f_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(flights)")).fetchall()]
            if "data_source" not in f_cols:
                conn.execute(
                    text("ALTER TABLE flights ADD COLUMN data_source VARCHAR(32) NOT NULL DEFAULT 'SYNTHETIC_DB'")
                )
            b_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(pnr_bookings)")).fetchall()]
            if "booked_flight_source" not in b_cols:
                conn.execute(
                    text("ALTER TABLE pnr_bookings ADD COLUMN booked_flight_source VARCHAR(32) NOT NULL DEFAULT 'STAFF_CREATED'")
                )
            if "booked_fare_source" not in b_cols:
                conn.execute(
                    text("ALTER TABLE pnr_bookings ADD COLUMN booked_fare_source VARCHAR(32) NOT NULL DEFAULT 'SIMULATED_FARE'")
                )
            conn.commit()
        else:
            conn.execute(
                text(
                    "ALTER TABLE flights ADD COLUMN IF NOT EXISTS "
                    "data_source VARCHAR(32) NOT NULL DEFAULT 'SYNTHETIC_DB'"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE pnr_bookings ADD COLUMN IF NOT EXISTS "
                    "booked_flight_source VARCHAR(32) NOT NULL DEFAULT 'STAFF_CREATED'"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE pnr_bookings ADD COLUMN IF NOT EXISTS "
                    "booked_fare_source VARCHAR(32) NOT NULL DEFAULT 'SIMULATED_FARE'"
                )
            )
            conn.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure schema exists and seed deterministic hackathon data
    assert db_manager.engine is not None
    Base.metadata.create_all(bind=db_manager.engine)
    _ensure_flight_data_source_column()
    assert db_manager.SessionLocal is not None
    with db_manager.SessionLocal() as db:
        seed_database(db)

    register_event_workers()
    await event_bus.start()
    yield
    await event_bus.stop()


app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_SUBTITLE,
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def clean_validation_exception_handler(_request: Request, exc: RequestValidationError):
    errors = exc.errors()
    message = "Please check your input and try again."
    if errors:
        first = errors[0]
        loc = first.get("loc") or []
        field = str(loc[-1]) if loc else ""
        raw_msg = str(first.get("msg") or "")
        if field == "email" or "email" in raw_msg.lower():
            message = "Please enter a valid email address (for example, name@company.com)."
        elif field == "password" and "at least" in raw_msg.lower():
            message = "Password must be at least 8 characters long."
        elif field == "full_name":
            message = "Please enter your full name (at least 2 characters)."
        else:
            clean = raw_msg.replace("Value error, ", "").strip()
            message = f"{field.replace('_', ' ').title()}: {clean}." if field else clean
    return JSONResponse(status_code=422, content={"detail": message})

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=(
        r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
        if settings.APP_ENV.lower() != "production"
        else None
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RateLimitAndObservabilityMiddleware, max_requests_per_minute=240)

API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(flights.router, prefix=API_PREFIX)
app.include_router(bookings.router, prefix=API_PREFIX)
app.include_router(baggage.router, prefix=API_PREFIX)
app.include_router(agent.router, prefix=API_PREFIX)
app.include_router(ops.router, prefix=API_PREFIX)
app.include_router(policies.router, prefix=API_PREFIX)
app.include_router(monitoring.router, prefix=API_PREFIX)
# Also expose /metrics at root for standard Prometheus scraping
app.add_api_route("/metrics", monitoring.prometheus_metrics, methods=["GET"], include_in_schema=False)


@app.get("/")
def root():
    return {
        "application": settings.APP_NAME,
        "subtitle": settings.APP_SUBTITLE,
        "docs_url": "/docs",
        "health_url": f"{API_PREFIX}/monitoring/health",
    }


@app.websocket("/ws/updates")
async def websocket_updates(
    websocket: WebSocket,
    role: str = "passenger",
    user_id: str = "",
    airline_id: str = "",
):
    await ws_hub.connect(websocket, role=role, user_id=user_id, airline_id=airline_id)
    try:
        while True:
            # Keep connection alive; echo ping/heartbeat if client sends text
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text('{"event":"pong","payload":{}}')
    except WebSocketDisconnect:
        await ws_hub.disconnect(websocket)
    except Exception:
        await ws_hub.disconnect(websocket)

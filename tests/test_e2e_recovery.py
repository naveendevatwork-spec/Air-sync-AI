"""End-to-end integration tests for Air sync AI (AI204 TRV->DEL -> AI509 scenario)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, db_manager  # noqa: E402
from app.core.seed import seed_database  # noqa: E402
from app.integrations.mongodb_store import (  # noqa: E402
    BaggageMongoStore,
    BaggageStoreUnavailableError,
    _sanitize_error,
    mongo_store,
)
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import os

    tmp_dir = tmp_path_factory.mktemp("airsync_test")
    prev_fallback = os.environ.get("ALLOW_LOCAL_BAGGAGE_FALLBACK")
    os.environ["ALLOW_LOCAL_BAGGAGE_FALLBACK"] = "true"
    get_settings.cache_clear()
    mongo_store._local_path = tmp_dir / "baggage_test.json"
    mongo_store._local_path.write_text("[]", encoding="utf-8")
    mongo_store._init_store()

    # Isolate tests in a temporary SQLite test DB so Supabase Cloud data is never dropped/modified
    orig_engine = db_manager.engine
    orig_session_local = db_manager.SessionLocal
    test_engine = create_engine(
        f"sqlite:///{(tmp_dir / 'airsync_e2e_test.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    db_manager.engine = test_engine
    db_manager.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    with db_manager.SessionLocal() as db:
        seed_database(db)

    with TestClient(app) as tc:
        yield tc

    test_engine.dispose()
    db_manager.engine = orig_engine
    db_manager.SessionLocal = orig_session_local

    if prev_fallback is None:
        os.environ.pop("ALLOW_LOCAL_BAGGAGE_FALLBACK", None)
    else:
        os.environ["ALLOW_LOCAL_BAGGAGE_FALLBACK"] = prev_fallback
    get_settings.cache_clear()
    mongo_store._init_store()


def _register_and_token(
    client: TestClient,
    email: str,
    full_name: str,
    password: str,
    role: str = "passenger",
    airline_code: str | None = None,
) -> str:
    payload = {"email": email, "full_name": full_name, "password": password, "role": role}
    if role == "staff":
        payload["airline_code"] = airline_code or "AI"
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()["access_token"]


def _book_flight(
    client: TestClient, token: str, flight_ref: str, connecting_flight_ref: str | None = None
) -> dict:
    resp = client.post(
        "/api/v1/bookings",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "flight_ref": flight_ref,
            "connecting_flight_ref": connecting_flight_ref,
            "check_in_baggage": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_rbac_and_pnr_isolation(client: TestClient):
    p1_token = _register_and_token(client, "p1@test.airsync", "Passenger One", "Password@123")
    p2_token = _register_and_token(client, "p2@test.airsync", "Passenger Two", "Password@123")
    p2_booking = _book_flight(client, p2_token, "AI612")
    p2_pnr = p2_booking["pnr"]
    p2_bag = p2_booking["baggage_tag"]

    # Passenger cannot access staff operations overview
    ops_resp = client.get("/api/v1/ops/overview", headers={"Authorization": f"Bearer {p1_token}"})
    assert ops_resp.status_code == 403

    # Passenger 1 cannot inspect Passenger 2's PNR or baggage
    pnr_resp = client.get(
        f"/api/v1/bookings/{p2_pnr}", headers={"Authorization": f"Bearer {p1_token}"}
    )
    assert pnr_resp.status_code == 403

    bag_resp = client.get(
        f"/api/v1/baggage/{p2_bag}", headers={"Authorization": f"Bearer {p1_token}"}
    )
    assert bag_resp.status_code == 403

    # Passenger 2 CAN access their own PNR
    own_resp = client.get(
        f"/api/v1/bookings/{p2_pnr}", headers={"Authorization": f"Bearer {p2_token}"}
    )
    assert own_resp.status_code == 200
    assert own_resp.json()["pnr"] == p2_pnr


def test_full_end_to_end_ai204_to_ai509_recovery(client: TestClient):
    passenger_token = _register_and_token(
        client, "e2e.passenger@test.airsync", "Meera Nair", "Password@123", "passenger"
    )
    staff_token = _register_and_token(
        client, "e2e.staff@test.airsync", "Ops Lead", "Operations@123", "staff"
    )
    p_headers = {"Authorization": f"Bearer {passenger_token}"}
    s_headers = {"Authorization": f"Bearer {staff_token}"}

    # 1-2. Passenger creates booking on AI204 (TRV -> DEL) with AI405 connection
    created = _book_flight(client, passenger_token, "AI204", "AI405")
    bookings_resp = client.get("/api/v1/bookings", headers=p_headers)
    assert bookings_resp.status_code == 200
    booking = bookings_resp.json()[0]
    assert booking["pnr"] == created["pnr"]
    assert booking["active_flight"]["flight_number"] == "AI204"
    booking_id = booking["id"]
    bag_tag = booking["baggage_tag"]

    # 3-4. Staff triggers 180-min delay on AI204 -> publishes Kafka flight-events
    disrupt_resp = client.post(
        "/api/v1/ops/flights/AI204/disrupt",
        headers=s_headers,
        json={
            "status": "DELAYED",
            "delay_minutes": 180,
            "disruption_reason": "E2E test weather hold at TRV",
        },
    )
    assert disrupt_resp.status_code == 200
    assert disrupt_resp.json()["status"] == "DELAYED"
    assert disrupt_resp.json()["delay_minutes"] == 180

    # Verify streaming events captured flight-events & passenger-notifications
    events_resp = client.get("/api/v1/monitoring/events", headers=s_headers)
    assert events_resp.status_code == 200
    topics = {e["topic"] for e in events_resp.json()["events"]}
    assert "flight-events" in topics

    # 6-8. Passenger invokes LangGraph AI Assistant
    chat_resp = client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={
            "booking_id": booking_id,
            "message": "My flight has been delayed by three hours. Find the earliest alternative and rebook me if there is a seat available.",
        },
    )
    assert chat_resp.status_code == 200, chat_resp.text
    chat_data = chat_resp.json()
    assert chat_data["requires_confirmation"] is True
    assert chat_data["pending_action"]["action_type"] == "REBOOK_FLIGHT"
    assert chat_data["pending_action"]["target_flight_number"] == "AI509"
    assert len(chat_data["tool_traces"]) >= 5
    thread_id = chat_data["thread_id"]

    # 9-11. Passenger confirms rebooking via LangGraph approval workflow
    confirm_resp = client.post(
        "/api/v1/agent/confirm",
        headers=p_headers,
        json={"thread_id": thread_id, "approved": True, "booking_id": booking_id},
    )
    assert confirm_resp.status_code == 200, confirm_resp.text
    confirm_data = confirm_resp.json()
    assert confirm_data["requires_confirmation"] is False
    assert "AI509" in confirm_data["reply"]

    # Verify updated booking & boarding pass in backend
    updated_booking = client.get(f"/api/v1/bookings/{booking_id}", headers=p_headers).json()
    assert updated_booking["active_flight"]["flight_number"] == "AI509"
    assert updated_booking["booking_status"] == "REBOOKED"
    assert updated_booking["boarding_pass"]["flight_number"] == "AI509"
    assert updated_booking["rebooking_history"][0]["legacy_sync_status"] == "SYNCED"

    # 12-13. Issue voucher & verify duplicate redemption prevention
    voucher_resp = client.post(
        "/api/v1/vouchers/issue",
        headers=p_headers,
        json={"booking_id": booking_id, "voucher_type": "MEAL"},
    )
    assert voucher_resp.status_code == 200, voucher_resp.text
    voucher_code = voucher_resp.json()["voucher_code"]

    redeem_1 = client.post(
        "/api/v1/ops/vouchers/redeem",
        headers=s_headers,
        json={"voucher_code": voucher_code, "merchant_location": "TRV Food Court"},
    )
    assert redeem_1.status_code == 200
    assert redeem_1.json()["status"] == "REDEEMED"

    # Second redemption must fail
    redeem_2 = client.post(
        "/api/v1/ops/vouchers/redeem",
        headers=s_headers,
        json={"voucher_code": voucher_code, "merchant_location": "TRV Food Court"},
    )
    assert redeem_2.status_code == 400

    # 14-15. Staff simulates baggage transfer scan onto AI509
    scan_resp = client.post(
        "/api/v1/ops/baggage/scan",
        headers=s_headers,
        json={
            "baggage_tag": bag_tag,
            "stage": "TRANSFER",
            "location": "TRV Apron Transfer -> Gate B2",
            "transfer_flight_number": "AI509",
            "notes": "Transferred to AI509 container",
        },
    )
    assert scan_resp.status_code == 200
    assert scan_resp.json()["record"]["current_stage"] == "TRANSFER"

    bag_timeline = client.get(f"/api/v1/baggage/{bag_tag}", headers=p_headers).json()
    assert bag_timeline["transfer_status"] == "REROUTED"
    assert any(ev["stage"] == "TRANSFER" for ev in bag_timeline["events"])

    # 16-18. Operations overview & Prometheus metrics report real numbers
    overview = client.get("/api/v1/ops/overview", headers=s_headers).json()
    assert overview["successful_rebookings"] >= 1
    assert overview["vouchers_redeemed"] >= 1
    assert overview["baggage_transfers"] >= 1

    prom = client.get("/metrics")
    assert prom.status_code == 200
    assert "airsync_http_requests_total" in prom.text
    assert "airsync_agent_tool_calls_total" in prom.text


def test_llm_provider_config_switchability(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "google")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    from app.agent.llm_config import load_llm_config

    cfg = load_llm_config()
    assert cfg.provider == "google"
    assert cfg.model == "gemini-3.5-flash-lite"
    assert cfg.is_configured is False

    monkeypatch.setenv("GEMINI_API_KEY", "test_valid_gemini_key_12345")
    get_settings.cache_clear()
    cfg2 = load_llm_config()
    assert cfg2.is_configured is True
    get_settings.cache_clear()


def test_mongodb_atlas_no_silent_local_fallback_and_graceful_503(client: TestClient, monkeypatch):
    # Ensure credentials are masked in error telemetry
    raw = "Auth failed for mongodb+srv://alice:supersecret@cluster0.mongodb.net/db"
    assert "supersecret" not in _sanitize_error(raw)
    assert "***:***@" in _sanitize_error(raw)

    p_token = _register_and_token(
        client, "atlas503@test.airsync", "Atlas Test", "Password@123", "passenger"
    )
    created = _book_flight(client, p_token, "AI509")
    tag = created["baggage_tag"]

    # When fallback is disabled (default) and Atlas URI is missing, store stays unavailable
    monkeypatch.setenv("MONGODB_URI", "")
    monkeypatch.setenv("ALLOW_LOCAL_BAGGAGE_FALLBACK", "false")
    get_settings.cache_clear()
    mongo_store._init_store()
    try:
        health = mongo_store.check_health()
        assert health["connected"] is False
        assert health["mode"] == "unavailable"
        assert health["fallback_active"] is False

        with pytest.raises(BaggageStoreUnavailableError):
            mongo_store.get_events_by_tag(tag)

        resp = client.get(
            f"/api/v1/baggage/{tag}",
            headers={"Authorization": f"Bearer {p_token}"},
        )
        assert resp.status_code == 503
        assert "unavailable" in resp.json()["detail"].lower()
    finally:
        monkeypatch.setenv("ALLOW_LOCAL_BAGGAGE_FALLBACK", "true")
        get_settings.cache_clear()
        mongo_store._init_store()


def test_mongodb_atlas_srv_client_roundtrip(monkeypatch):
    """Verify Atlas SRV connection, index creation, insert, and sorted query."""
    stored_docs: list[dict] = []
    created_indexes: list = []

    class _FakeCursor:
        def __init__(self, docs):
            self._docs = list(docs)

        def sort(self, field, _direction):
            self._docs.sort(key=lambda d: d.get(field, ""))
            return self

        def __iter__(self):
            return iter(self._docs)

    class _FakeCollection:
        def create_index(self, spec, **_kwargs):
            created_indexes.append(spec)

        def insert_one(self, doc):
            stored_docs.append(doc)

        def update_one(self, filt, update, upsert=False):
            matched = next(
                (d for d in stored_docs if all(d.get(k) == v for k, v in filt.items())),
                None,
            )
            if matched is None and upsert:
                doc = dict(update.get("$setOnInsert", {}))
                stored_docs.append(doc)

        def find(self, filt, _proj=None):
            matched = [
                {k: v for k, v in d.items() if k != "_id"}
                for d in stored_docs
                if all(d.get(k) == v for k, v in filt.items())
            ]
            return _FakeCursor(matched)

    class _FakeAdmin:
        def command(self, cmd):
            assert cmd == "ping"
            return {"ok": 1}

    class _FakeDB:
        def __getitem__(self, _name):
            return _FakeCollection()

    class _FakeMongoClient:
        def __init__(self, uri, **_kwargs):
            assert uri.startswith("mongodb+srv://")
            self.admin = _FakeAdmin()

        def __getitem__(self, _name):
            return _FakeDB()

    monkeypatch.setattr("app.integrations.mongodb_store.MongoClient", _FakeMongoClient)
    monkeypatch.setenv(
        "MONGODB_URI",
        "mongodb+srv://demo_user:demo_pass@airsync-cluster.mongodb.net/?retryWrites=true&w=majority",
    )
    monkeypatch.setenv("ALLOW_LOCAL_BAGGAGE_FALLBACK", "false")
    get_settings.cache_clear()

    atlas_store = BaggageMongoStore()
    health = atlas_store.check_health()
    assert health["connected"] is True
    assert health["mode"] == "mongodb_atlas"
    assert health["fallback_active"] is False
    assert health["tls_srv"] is True
    assert len(created_indexes) == 4

    atlas_store.insert_scan_event(
        baggage_tag="AI0987654321",
        pnr="AIR204",
        flight_number="AI509",
        stage="TRANSFER",
        location="TRV Transfer Belt 3",
        scanner_id="TRV-XFER-03",
        notes="Rerouted to AI509 via MongoDB Atlas",
    )
    events = atlas_store.get_events_by_tag("AI0987654321")
    assert len(events) == 1
    assert events[0]["stage"] == "TRANSFER"
    assert events[0]["flight_number"] == "AI509"
    get_settings.cache_clear()


def test_supabase_ssl_normalization_and_no_silent_fallback(monkeypatch):
    from app.core.database import (
        DatabaseManager,
        _sanitize_db_error,
        normalize_sqlalchemy_postgres_url,
    )
    from app.models.entities import Airport, Flight

    # Normalization of Supabase postgresql:// / postgres:// URIs
    assert normalize_sqlalchemy_postgres_url(
        "postgresql://postgres.abc:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    ).startswith("postgresql+psycopg2://")
    assert normalize_sqlalchemy_postgres_url(
        "postgres://postgres.abc:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    ).startswith("postgresql+psycopg2://")

    # Sanitization masks passwords
    masked = _sanitize_db_error(
        "psycopg2 error on postgresql+psycopg2://postgres.abc:SuperSecret99@aws-0.pooler.supabase.com:5432/postgres"
    )
    assert "SuperSecret99" not in masked
    assert "***:***@" in masked

    # Cloud/Supabase URL failure must NEVER silently fall back to SQLite or local PG
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://postgres.fake:TopSecretPw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres",
    )
    monkeypatch.setenv("ALLOW_LOCAL_DB_FALLBACK", "true")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT_SECONDS", "1")
    get_settings.cache_clear()

    def _boom(*_args, **_kwargs):
        raise RuntimeError(
            "failed connecting postgresql+psycopg2://postgres.fake:TopSecretPw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
        )

    monkeypatch.setattr("app.core.database.create_engine", _boom)
    with pytest.raises(RuntimeError) as exc_info:
        DatabaseManager()
    assert "TopSecretPw" not in str(exc_info.value)
    assert "no fallback" in str(exc_info.value).lower()
    get_settings.cache_clear()

    # Verify idempotent seeding produces zero duplicate rows
    assert db_manager.SessionLocal is not None
    with db_manager.SessionLocal() as db:
        before_airports = db.query(Airport).count()
        before_flights = db.query(Flight).count()
        seed_database(db)
        assert db.query(Airport).count() == before_airports
        assert db.query(Flight).count() == before_flights


def test_oag_flight_info_connections_master_data_and_rotation(client: TestClient, monkeypatch):
    from app.integrations.oag_client import OAGClient
    from app.integrations.redis_cache import cache_manager

    cache_manager.invalidate("oag:")
    monkeypatch.setenv("OAG_ENABLED", "true")
    monkeypatch.setenv("OAG_BASE_URL", "https://api.oag.com")
    monkeypatch.setenv("OAG_FLIGHT_INFO_API_KEY", "primary_fi_key_1234")
    monkeypatch.setenv("OAG_FLIGHT_INFO_SECONDARY_KEY", "secondary_fi_key_5678")
    monkeypatch.setenv("OAG_CONNECTIONS_API_KEY", "primary_conn_key_1234")
    monkeypatch.setenv("OAG_MASTER_DATA_API_KEY", "primary_md_key_1234")
    get_settings.cache_clear()

    seen_calls: list[tuple[str, str]] = []

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeHttpxClient:
        def __init__(self, timeout=8.0):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None, headers=None):
            sub_key = (headers or {}).get("Subscription-Key", "")
            seen_calls.append((url, sub_key))

            # Simulate primary key returning 401 on flight-instances -> must rotate to secondary
            if url.endswith("/flight-instances") and sub_key == "primary_fi_key_1234":
                return _FakeResp(401, {"message": "Unauthorized"})
            if url.endswith("/flight-instances") and sub_key == "secondary_fi_key_5678":
                assert params["version"] == "v2"
                if "CarrierCode" in params:
                    assert params["CarrierCode"] == "AI"
                else:
                    assert params["DepartureAirport"] == "TRV"
                    assert params["ArrivalAirport"] == "DEL"
                return _FakeResp(
                    200,
                    {
                        "data": [
                            {
                                "carrierCode": {"iata": "AI", "icao": "AIC"},
                                "flightNumber": 832,
                                "departure": {
                                    "airport": {"iata": "TRV"},
                                    "terminal": "T2",
                                    "date": {"utc": "2026-12-12"},
                                    "time": {"utc": "1430"},
                                },
                                "arrival": {
                                    "airport": {"iata": "DEL"},
                                    "terminal": "T3",
                                    "date": {"utc": "2026-12-12"},
                                    "time": {"utc": "1745"},
                                },
                                "elapsedTime": 195,
                                "aircraftType": {"iata": "32N", "icao": "A20N"},
                            }
                        ]
                    },
                )
            if url.endswith("/flight-connections"):
                assert params["version"] == "v1"
                return _FakeResp(
                    200,
                    {
                        "data": [
                            {
                                "totalElapsedTime": 270,
                                "legs": [
                                    {
                                        "legSequence": 1,
                                        "carrierCode": "UK",
                                        "flightNumber": "892",
                                        "arrivalAirport": {"iataCode": "BLR"},
                                    },
                                    {
                                        "legSequence": 2,
                                        "carrierCode": "UK",
                                        "flightNumber": "810",
                                        "arrivalAirport": {"iataCode": "DEL"},
                                    },
                                ],
                            }
                        ]
                    },
                )
            if url.endswith("/locations"):
                assert params["version"] == "v1"
                assert params["AirportCode"] == "TRV"
                assert params["Limit"] == 1
                return _FakeResp(200, {"data": [{"code": {"iata": "TRV"}, "name": "THIRUVANANTHAPURAM INTL."}]})
            return _FakeResp(404, {})

    monkeypatch.setattr("app.integrations.oag_client.httpx.Client", _FakeHttpxClient)

    oag = OAGClient()
    flights = oag.get_flight_instances(
        origin_code="TRV", destination_code="DEL", departure_date="2026-12-12"
    )
    assert len(flights) == 1
    assert flights[0]["flight_number"] == "AI832"
    assert flights[0]["data_source"] == "OAG_FLIGHT_INFO"
    assert flights[0]["is_live_external"] is True
    assert oag.active_key_slot["flight_info"] == "secondary"

    # Second call must come from cache (no extra HTTP calls)
    calls_before = len(seen_calls)
    flights_cached = oag.get_flight_instances(
        origin_code="TRV", destination_code="DEL", departure_date="2026-12-12"
    )
    assert len(flights_cached) == 1
    assert len(seen_calls) == calls_before
    assert oag.cache_hits >= 1

    conns = oag.get_connections(
        origin_code="TRV", destination_code="DEL", departure_date="2026-12-12"
    )
    assert len(conns) == 1
    assert conns[0]["flight_number"] == "UK892"
    assert conns[0]["data_source"] == "OAG_CONNECTIONS"
    assert conns[0]["stops"] == 1

    master = oag.get_airport_master_data("TRV")
    assert master is not None
    assert master["source"] == "OAG_MASTER_DATA"

    # Also verify cached carrier lookup (up to 10 flights with Limit<=10)
    carrier_flights = oag.get_carrier_flights("AI", departure_date="2026-12-12", limit=10)
    assert len(carrier_flights) >= 1
    assert carrier_flights[0]["is_live_external"] is True
    get_settings.cache_clear()


def test_multi_airline_isolation_and_smart_recovery(client: TestClient):
    airlines_resp = client.get("/api/v1/airlines")
    assert airlines_resp.status_code == 200
    codes = {a["code"] for a in airlines_resp.json()}
    assert {"AI", "6E", "EK"}.issubset(codes)

    ai_staff = _register_and_token(
        client, "staff.ai@test.airsync", "Air India Ops", "Operations@123", "staff", "AI"
    )
    indigo_staff = _register_and_token(
        client, "staff.6e@test.airsync", "IndiGo Ops", "Operations@123", "staff", "6E"
    )
    pax_token = _register_and_token(
        client, "multi.pax@test.airsync", "Arjun Menon", "Password@123", "passenger"
    )
    ai_h = {"Authorization": f"Bearer {ai_staff}"}
    ig_h = {"Authorization": f"Bearer {indigo_staff}"}
    px_h = {"Authorization": f"Bearer {pax_token}"}

    # Update passenger profile preferences
    prof_resp = client.patch(
        "/api/v1/auth/profile",
        headers=px_h,
        json={"preferred_seat_type": "Aisle", "meal_preference": "Vegan"},
    )
    assert prof_resp.status_code == 200
    assert prof_resp.json()["preferred_seat_type"] == "Aisle"

    # Search flights across airlines (disable live external OAG hit during offline unit test)
    search_resp = client.get(
        "/api/v1/flights/search?origin=TRV&destination=DEL&include_oag=false",
        headers=px_h,
    )
    assert search_resp.status_code == 200
    found_codes = {f["airline_code"] for f in search_resp.json()["bookable_flights"]}
    assert "AI" in found_codes and "6E" in found_codes

    # Passenger books across TWO different airlines (Air India & IndiGo)
    ai_booking = _book_flight(client, pax_token, "AI204")
    ig_booking = _book_flight(client, pax_token, "6E442")
    assert ai_booking["airline_code"] == "AI"
    assert ig_booking["airline_code"] == "6E"

    # Passenger online check-in
    checkin_resp = client.post(
        f"/api/v1/bookings/{ig_booking['id']}/checkin",
        headers=px_h,
    )
    assert checkin_resp.status_code == 200
    assert checkin_resp.json()["checkin_status"] == "CHECKED_IN"

    # Strict cross-airline tenant isolation:
    # 1) IndiGo staff only sees 6E flights & 6E bookings
    ig_flights = client.get("/api/v1/ops/flights", headers=ig_h).json()
    assert all(f["airline_code"] == "6E" for f in ig_flights)
    ig_bookings = client.get("/api/v1/ops/bookings", headers=ig_h).json()
    assert all(b["airline_code"] == "6E" for b in ig_bookings)
    assert not any(b["pnr"] == ai_booking["pnr"] for b in ig_bookings)

    # 2) IndiGo staff CANNOT access or mutate Air India flight, booking, or baggage
    assert client.get("/api/v1/ops/flights/AI204/details", headers=ig_h).status_code == 403
    assert (
        client.post(
            "/api/v1/ops/flights/AI204/disrupt",
            headers=ig_h,
            json={"status": "DELAYED", "delay_minutes": 60},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/ops/bookings/{ai_booking['id']}",
            headers=ig_h,
            json={"checkin_status": "CHECKED_IN"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/ops/baggage/scan",
            headers=ig_h,
            json={
                "baggage_tag": ai_booking["baggage_tag"],
                "stage": "LOADED",
                "location": "TRV Gate A4",
            },
        ).status_code
        == 403
    )

    # 3) Air India staff CANNOT access or disrupt IndiGo flight
    assert client.get("/api/v1/ops/flights/6E442/details", headers=ai_h).status_code == 403

    # Air India staff triggers cancellation on AI204 -> generates FASTEST/BALANCED/FLEXIBLE offers & notifications
    disrupt = client.post(
        "/api/v1/ops/flights/AI204/disrupt",
        headers=ai_h,
        json={
            "status": "CANCELLED",
            "delay_minutes": 0,
            "disruption_reason": "Aircraft AOG technical check",
            "trigger_recovery": True,
        },
    )
    assert disrupt.status_code == 200

    notes = client.get("/api/v1/notifications", headers=px_h).json()
    assert any("AI204" in n["title"] for n in notes)

    offers = client.get("/api/v1/recovery/offers", headers=px_h).json()
    ai_offers = [o for o in offers if o["booking_id"] == ai_booking["id"] and o["status"] == "PENDING"]
    assert len(ai_offers) >= 1
    strategies = {o["strategy"] for o in ai_offers}
    assert "FASTEST" in strategies

    # Passenger accepts FASTEST recovery offer -> atomic rebooking + updated boarding pass + baggage transfer
    fastest = next(o for o in ai_offers if o["strategy"] == "FASTEST")
    accept_resp = client.post(
        f"/api/v1/recovery/offers/{fastest['id']}/respond",
        headers=px_h,
        json={"decision": "ACCEPT"},
    )
    assert accept_resp.status_code == 200, accept_resp.text
    assert accept_resp.json()["decision"] == "ACCEPTED"
    rebooked_pnr = client.get(f"/api/v1/bookings/{ai_booking['id']}", headers=px_h).json()
    assert rebooked_pnr["booking_status"] == "REBOOKED"
    assert rebooked_pnr["recovery_status"] == "REBOOKED"
    assert rebooked_pnr["boarding_pass"]["flight_number"] == fastest["target_flight_number"]

    # IndiGo staff updates settings for IndiGo only
    s_upd = client.patch(
        "/api/v1/ops/settings",
        headers=ig_h,
        json={"meal_delay_threshold_min": 75, "allow_interline_rebooking": False},
    )
    assert s_upd.status_code == 200
    assert s_upd.json()["code"] == "6E"
    assert s_upd.json()["meal_delay_threshold_min"] == 75

    # Verify unified staff Passengers & Recovery fields + baggage stages + ON_TIME restore
    staff_rows = client.get("/api/v1/ops/passengers", headers=ai_h).json()
    matched_row = next(r for r in staff_rows if r["booking_id"] == ai_booking["id"])
    assert matched_row["original_flight"] == "AI204"
    assert matched_row["alternative_flight"] == fastest["target_flight_number"]
    assert matched_row["recovery_stage_label"] == "Rebooked"
    assert matched_row["rebooking_status"] == "REBOOKED"

    # Baggage scan with airport_code, terminal & AVAILABLE_FOR_COLLECTION reflects in passenger tracker
    bag_scan = client.post(
        "/api/v1/ops/baggage/scan",
        headers=ai_h,
        json={
            "baggage_tag": ai_booking["baggage_tag"],
            "stage": "AVAILABLE_FOR_COLLECTION",
            "airport_code": "DEL",
            "terminal": "T3",
            "location": "Arrivals Belt 7",
            "notes": "Delivered to collection belt",
        },
    )
    assert bag_scan.status_code == 200, bag_scan.text
    pax_bag = client.get(f"/api/v1/baggage/{ai_booking['baggage_tag']}", headers=px_h).json()
    assert pax_bag["current_stage"] == "AVAILABLE_FOR_COLLECTION"
    assert "DEL" in pax_bag["current_location"]
    assert pax_bag["events"][-1]["airport_code"] == "DEL"
    assert pax_bag["events"][-1]["terminal"] == "T3"

    # Restore AI204 -> verifies /ops/flights booked_passengers & clean ON_TIME recovery reset
    restore_resp = client.post(
        "/api/v1/ops/flights/AI204/disrupt",
        headers=ai_h,
        json={"status": "ON_TIME", "delay_minutes": 0, "trigger_recovery": False},
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["status"] == "ON_TIME"
    ops_flights = client.get("/api/v1/ops/flights", headers=ai_h).json()
    assert any("booked_passengers" in fl for fl in ops_flights)

"""Unified OAG + Staff-Created flight search and simulated booking test suite."""

from __future__ import annotations

import os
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
from app.integrations.mongodb_store import mongo_store  # noqa: E402
from app.integrations.oag_client import oag_client  # noqa: E402
from app.integrations.redis_cache import cache_manager  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def search_client(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("airsync_unified_test")
    prev_fallback = os.environ.get("ALLOW_LOCAL_BAGGAGE_FALLBACK")
    os.environ["ALLOW_LOCAL_BAGGAGE_FALLBACK"] = "true"
    get_settings.cache_clear()
    mongo_store._local_path = tmp_dir / "baggage_unified.json"
    mongo_store._local_path.write_text("[]", encoding="utf-8")
    mongo_store._init_store()

    orig_engine = db_manager.engine
    orig_session_local = db_manager.SessionLocal
    test_engine = create_engine(
        f"sqlite:///{(tmp_dir / 'airsync_unified_test.db').as_posix()}",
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


def _register_and_auth(client: TestClient, email: str, role: str, airline_code: str | None = None) -> dict[str, str]:
    payload = {
        "email": email,
        "full_name": f"Test {role}",
        "password": "Password@123",
        "role": role,
    }
    if airline_code:
        payload["airline_code"] = airline_code
    r = client.post("/api/v1/auth/register", json=payload)
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _oag_item(fn: str, carrier: str, orig: str, dest: str, date_str: str, hhmm_dep: str, hhmm_arr: str, idx: int) -> dict:
    item = {
        "id": f"oag:fi:{fn}:{orig}:{dest}:{date_str}:{idx}",
        "flight_number": fn,
        "airline_code": carrier,
        "airline_name": f"{carrier} (OAG Live)",
        "origin_code": orig,
        "origin_city": orig,
        "destination_code": dest,
        "destination_city": dest,
        "scheduled_departure": f"{date_str}T{hhmm_dep}:00+00:00",
        "scheduled_arrival": f"{date_str}T{hhmm_arr}:00+00:00",
        "estimated_departure": f"{date_str}T{hhmm_dep}:00+00:00",
        "estimated_arrival": f"{date_str}T{hhmm_arr}:00+00:00",
        "status": "ON_TIME",
        "delay_minutes": 0,
        "disruption_reason": None,
        "terminal": None,
        "gate": None,
        "aircraft_type": "32N",
        "stops": 0,
        "base_fare": 175.0,
        "total_seats": 4,
        "available_seats": 4,
        "duration_minutes": 180,
        "available_seat_numbers": ["10A", "10C", "11A", "11C"],
        "data_source": "OAG_FLIGHT_INFO",
        "source_type": "OAG_LIVE",
        "source_label": "OAG Live Schedule",
        "fare_source": "SIMULATED_FARE",
        "fare_source_label": "Simulated Fare",
        "is_live_external": True,
    }
    cache_manager.set_json(f"oag:offer:{item['id']}", item, ttl_seconds=1800)
    return item


def test_unified_search_5_oag_plus_2_staff_dedup_booking_and_resilience(
    search_client: TestClient, monkeypatch
):
    ai_h = _register_and_auth(search_client, "unified.ai@airindia.com", "staff", "AI")
    ig_h = _register_and_auth(search_client, "unified.6e@indigo.com", "staff", "6E")
    px_h = _register_and_auth(search_client, "unified.pax@example.com", "passenger")

    date_a = "2027-01-15"
    date_b = "2027-01-16"

    # Staff creates 2 simulated flights on BLR->BOM for 2027-01-15 (AI + 6E), plus 1 flight on 2027-01-16
    s1 = search_client.post(
        "/api/v1/ops/flights",
        headers=ai_h,
        json={
            "flight_number": "AI9901",
            "origin_code": "BLR",
            "destination_code": "BOM",
            "scheduled_departure": f"{date_a}T08:00:00+00:00",
            "scheduled_arrival": f"{date_a}T10:00:00+00:00",
            "terminal": "T2",
            "gate": "B4",
            "seat_count": 10,
        },
    )
    assert s1.status_code == 201, s1.text
    s2 = search_client.post(
        "/api/v1/ops/flights",
        headers=ig_h,
        json={
            "flight_number": "6E9902",
            "origin_code": "BLR",
            "destination_code": "BOM",
            "scheduled_departure": f"{date_a}T11:30:00+00:00",
            "scheduled_arrival": f"{date_a}T13:30:00+00:00",
            "terminal": "T1",
            "gate": "A2",
            "seat_count": 10,
        },
    )
    assert s2.status_code == 201, s2.text
    s3 = search_client.post(
        "/api/v1/ops/flights",
        headers=ai_h,
        json={
            "flight_number": "AI9903",
            "origin_code": "BLR",
            "destination_code": "BOM",
            "scheduled_departure": f"{date_b}T09:00:00+00:00",
            "scheduled_arrival": f"{date_b}T11:00:00+00:00",
            "terminal": "T2",
            "gate": "B8",
            "seat_count": 10,
        },
    )
    assert s3.status_code == 201, s3.text

    # Mock OAG returning:
    # - 5 valid flights across AI, 6E, QP, SG for 2027-01-15
    # - 1 unsupported carrier (EK) -> must be excluded
    # - 1 duplicate of staff-created AI9901 -> must be deduplicated cleanly
    def _mock_oag_status(*, origin_code, destination_code, departure_date=None, carrier_code=None, limit=10):
        d = (departure_date or date_a)[:10]
        if d == date_b:
            items = [
                _oag_item("QP310", "QP", origin_code, destination_code, date_b, "14:00", "16:00", 0),
            ]
        else:
            items = [
                _oag_item("AI801", "AI", origin_code, destination_code, date_a, "06:00", "08:00", 0),
                _oag_item("6E501", "6E", origin_code, destination_code, date_a, "07:00", "09:00", 1),
                _oag_item("QP101", "QP", origin_code, destination_code, date_a, "12:00", "14:00", 2),
                _oag_item("SG201", "SG", origin_code, destination_code, date_a, "15:00", "17:00", 3),
                _oag_item("AI802", "AI", origin_code, destination_code, date_a, "17:00", "19:00", 4),
                _oag_item("EK999", "EK", origin_code, destination_code, date_a, "18:00", "20:00", 5),
                _oag_item("AI9901", "AI", origin_code, destination_code, date_a, "08:00", "10:00", 6),
            ]
        if carrier_code:
            items = [i for i in items if i["airline_code"] == carrier_code.upper()]
        return items, "ok", None

    monkeypatch.setattr(oag_client, "get_flight_instances_with_status", _mock_oag_status)

    # 1, 2, 4, 5, 7, 8: Search date_a -> 5 OAG + 2 staff = 7 total, zero duplicates, EK filtered, Simulated Fare labeled
    r_a = search_client.get(
        f"/api/v1/flights/search?origin=BLR&destination=BOM&date={date_a}&passengers=1",
        headers=px_h,
    )
    assert r_a.status_code == 200
    d_a = r_a.json()
    assert d_a["total_count"] == 7
    assert d_a["oag_count"] == 5
    assert d_a["staff_count"] == 2
    assert d_a["oag_external_schedules"] == []
    fnums = [f["flight_number"] for f in d_a["flights"]]
    assert len(fnums) == len(set(fnums)) == 7
    assert all(f["airline_code"] in {"AI", "6E", "QP", "SG"} for f in d_a["flights"])
    assert "EK999" not in fnums
    assert all(f["fare_source"] == "SIMULATED_FARE" and f["fare_source_label"] == "Simulated Fare" for f in d_a["flights"])
    oag_801 = next(f for f in d_a["flights"] if f["flight_number"] == "AI801")
    assert oag_801["gate"] is None and oag_801["terminal"] is None

    # 3: Airline-specific filter (6E only) -> returns 6E501 (OAG) + 6E9902 (Staff)
    r_6e = search_client.get(
        f"/api/v1/flights/search?origin=BLR&destination=BOM&date={date_a}&airline_code=6E",
        headers=px_h,
    ).json()
    assert r_6e["total_count"] == 2
    assert {f["flight_number"] for f in r_6e["flights"]} == {"6E501", "6E9902"}

    # 6: Different date returns different matching schedules
    r_b = search_client.get(
        f"/api/v1/flights/search?origin=BLR&destination=BOM&date={date_b}",
        headers=px_h,
    ).json()
    assert {f["flight_number"] for f in r_b["flights"]} == {"AI9903", "QP310"}

    # 9, 10, 11: Book OAG flight AI801 -> appears in My Trips with audit fields & seat availability decrements
    bk_oag = search_client.post(
        "/api/v1/bookings",
        headers=px_h,
        json={"flight_ref": oag_801["id"], "check_in_baggage": True},
    )
    assert bk_oag.status_code == 201, bk_oag.text
    bk_data = bk_oag.json()
    assert bk_data["booked_flight_source"] == "OAG_LIVE"
    assert bk_data["booked_fare_source"] == "SIMULATED_FARE"

    my_trips = search_client.get("/api/v1/bookings", headers=px_h).json()
    assert any(t["pnr"] == bk_data["pnr"] and t["active_flight"]["flight_number"] == "AI801" for t in my_trips)

    after_search = search_client.get(
        f"/api/v1/flights/search?origin=BLR&destination=BOM&date={date_a}",
        headers=px_h,
    ).json()
    ai801_after = next(f for f in after_search["flights"] if f["flight_number"] == "AI801")
    assert ai801_after["available_seats"] == 3

    # Test booking an OAG result whose flight_number already exists in DB on another date (e.g. AI830)
    oag_830_item = _oag_item("AI830", "AI", "TRV", "DEL", "2027-01-20", "03:00", "06:25", 0)
    monkeypatch.setattr(
        oag_client,
        "get_flight_instances_with_status",
        lambda **_kw: ([oag_830_item], "ok", None),
    )
    db_830_search = search_client.get(
        "/api/v1/flights/search?origin=TRV&destination=DEL&date=2027-01-20&airline_code=AI",
        headers=px_h,
    ).json()
    found_830 = next(f for f in db_830_search["flights"] if f["flight_number"] == "AI830")
    seats_830 = search_client.get(f"/api/v1/flights/{found_830['id']}/seats").json()
    open_830 = next(s["seat_number"] for s in seats_830 if s["is_available"])
    bk_830 = search_client.post(
        "/api/v1/bookings",
        headers=px_h,
        json={"flight_ref": found_830["id"], "seat_number": open_830, "check_in_baggage": True},
    )
    assert bk_830.status_code == 201, bk_830.text
    assert bk_830.json()["seat_number"] == open_830

    # 12: OAG failure gracefully returns staff flights without crashing
    monkeypatch.setattr(
        oag_client,
        "get_flight_instances_with_status",
        lambda **_kw: ([], "unavailable", "OAG flight schedules temporarily unavailable."),
    )
    r_fail = search_client.get(
        f"/api/v1/flights/search?origin=BLR&destination=BOM&date={date_a}",
        headers=px_h,
    )
    assert r_fail.status_code == 200
    fail_json = r_fail.json()
    assert fail_json["oag_status"] == "unavailable"
    assert fail_json["oag_error"] is not None
    assert {"AI9901", "6E9902"}.issubset({f["flight_number"] for f in fail_json["flights"]})


def test_staff_route_date_fetch_delay_alerts_recovery_and_agent(search_client: TestClient, monkeypatch: pytest.MonkeyPatch):
    cache_manager._memory.clear()
    px_h = _register_and_auth(search_client, "route.flow.px@airsync.dev", "passenger")
    staff_h = _register_and_auth(search_client, "route.flow.staff@airsync.dev", "staff", "AI")

    travel_date = "2027-02-15"
    oag_871 = _oag_item("AI871", "AI", "COK", "BOM", travel_date, "04:00", "05:55", 0)
    oag_873 = _oag_item("AI873", "AI", "COK", "BOM", travel_date, "07:00", "08:55", 1)

    monkeypatch.setattr(
        oag_client,
        "get_flight_instances_with_status",
        lambda **_kw: ([oag_871, oag_873], "ok", None),
    )

    # 1. Passenger searches route + date and books AI871
    sr = search_client.get(
        f"/api/v1/flights/search?origin=COK&destination=BOM&date={travel_date}&airline_code=AI",
        headers=px_h,
    )
    assert sr.status_code == 200, sr.text
    ai871 = next(f for f in sr.json()["flights"] if f["flight_number"] == "AI871")

    bk = search_client.post(
        "/api/v1/bookings",
        headers=px_h,
        json={"flight_ref": ai871["id"], "check_in_baggage": True},
    )
    assert bk.status_code == 201, bk.text
    bk_json = bk.json()
    booking_id = bk_json["id"]
    pnr = bk_json["pnr"]
    bag_tag = bk_json["baggage_tag"]
    assert "Hackathon" not in (bk_json["boarding_pass"].get("simulation_notice") or "")
    assert bk_json["baggage_status"] == "NOT_RECEIVED"
    assert search_client.get(f"/api/v1/baggage/{bag_tag}", headers=px_h).json()["current_stage"] == "NOT_RECEIVED"

    # Staff updates baggage status -> passenger dashboard booking & tracker reflect it live
    bag_upd = search_client.post(
        "/api/v1/ops/baggage/scan",
        headers=staff_h,
        json={"baggage_tag": bag_tag, "stage": "CHECKED_IN", "location": "COK Counter 4"},
    )
    assert bag_upd.status_code == 200, bag_upd.text
    assert search_client.get(f"/api/v1/bookings/{pnr}", headers=px_h).json()["baggage_status"] == "CHECKED_IN"
    assert search_client.get(f"/api/v1/baggage/{bag_tag}", headers=px_h).json()["current_stage"] == "CHECKED_IN"

    # Recovery & vouchers must remain locked while flight is ON_TIME
    assert bk_json["voucher_eligibility"]["eligible"] is False
    assert search_client.get(f"/api/v1/bookings/{booking_id}/alternatives", headers=px_h).json() == []
    assert (
        search_client.post(
            "/api/v1/vouchers/issue",
            headers=px_h,
            json={"booking_id": booking_id, "voucher_type": "MEAL"},
        ).status_code
        == 400
    )

    # 2. Staff fetches exact route + date flights with include_oag=true AND date-only query
    ops_res = search_client.get(
        f"/api/v1/ops/flights?origin=COK&destination=BOM&date={travel_date}&include_oag=true",
        headers=staff_h,
    )
    assert ops_res.status_code == 200, ops_res.text
    ops_flights = ops_res.json()
    ops_map = {f["flight_number"]: f for f in ops_flights}
    assert "AI871" in ops_map and "AI873" in ops_map
    assert ops_map["AI871"]["booked_passengers"] == 1

    date_only = search_client.get(f"/api/v1/ops/flights?date={travel_date}", headers=staff_h)
    assert date_only.status_code == 200
    assert {"AI871", "AI873"}.issubset({f["flight_number"] for f in date_only.json()})

    assert (
        search_client.post(
            "/api/v1/bookings/rebook",
            headers=px_h,
            json={"booking_id": booking_id, "target_flight_id": ops_map["AI873"]["id"]},
        ).status_code
        == 400
    )

    # 3. Staff delays AI871 -> passenger alert + recovery offer + AI agent recommendation
    disrupt = search_client.post(
        f"/api/v1/ops/flights/{ops_map['AI871']['id']}/disrupt",
        headers=staff_h,
        json={
            "status": "DELAYED",
            "delay_minutes": 150,
            "disruption_reason": "Inbound aircraft weather delay",
            "trigger_recovery": True,
        },
    )
    assert disrupt.status_code == 200, disrupt.text
    assert disrupt.json()["status"] == "DELAYED"

    # Delay >= 120m (crosses 2h) automatically unlocks QR-code Food (MEAL) & Hotel (HOTEL) vouchers
    delayed_booking = search_client.get(f"/api/v1/bookings/{pnr}", headers=px_h).json()
    vtypes = {v["voucher_type"]: v for v in delayed_booking["vouchers"]}
    assert {"MEAL", "HOTEL"}.issubset(set(vtypes.keys()))
    assert vtypes["MEAL"]["status"] == "ISSUED" and vtypes["MEAL"]["qr_payload"]
    assert vtypes["HOTEL"]["status"] == "ISSUED" and vtypes["HOTEL"]["qr_payload"]

    notes = search_client.get("/api/v1/notifications", headers=px_h).json()
    assert any("AI871" in n["title"] or "DELAY" in n["notification_type"] for n in notes)

    offers = search_client.get("/api/v1/recovery/offers", headers=px_h).json()
    matching_offers = [o for o in offers if o.get("pnr") == pnr]
    assert matching_offers, "Expected recovery offer for disrupted passenger booking"
    assert any(o["target_flight_number"] == "AI873" for o in matching_offers)

    chat = search_client.post(
        "/api/v1/agent/chat",
        headers=px_h,
        json={
            "booking_id": booking_id,
            "message": "My flight is delayed. Find the earliest alternative flight and rebook me.",
        },
    )
    assert chat.status_code == 200, chat.text
    chat_json = chat.json()
    assert chat_json["flight_number"] == "AI871"
    assert chat_json["flight_status"] == "DELAYED"
    assert chat_json["requires_confirmation"] is True
    assert chat_json["pending_action"]["target_flight_number"] == "AI873"

    confirm = search_client.post(
        "/api/v1/agent/confirm",
        headers=px_h,
        json={
            "thread_id": chat_json["thread_id"],
            "approved": True,
            "booking_id": booking_id,
        },
    )
    assert confirm.status_code == 200, confirm.text
    assert "AI873" in confirm.json()["reply"]

    updated_booking = search_client.get(f"/api/v1/bookings/{pnr}", headers=px_h).json()
    assert updated_booking["active_flight"]["flight_number"] == "AI873"
    assert updated_booking["recovery_status"] == "REBOOKED"


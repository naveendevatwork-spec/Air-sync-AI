"""Tests for parallel LangGraph routing, SSE streaming, token streaming, and MongoDB resilience."""

from __future__ import annotations

import json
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
from app.integrations.mongodb_store import BaggageStoreUnavailableError, mongo_store  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def stream_client(tmp_path_factory):
    import os

    tmp_dir = tmp_path_factory.mktemp("airsync_stream_test")
    prev_fallback = os.environ.get("ALLOW_LOCAL_BAGGAGE_FALLBACK")
    os.environ["ALLOW_LOCAL_BAGGAGE_FALLBACK"] = "true"
    get_settings.cache_clear()
    mongo_store._local_path = tmp_dir / "baggage_stream.json"
    mongo_store._local_path.write_text("[]", encoding="utf-8")
    mongo_store._init_store()

    orig_engine = db_manager.engine
    orig_session_local = db_manager.SessionLocal
    test_engine = create_engine(
        f"sqlite:///{(tmp_dir / 'airsync_stream_test.db').as_posix()}",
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


def _parse_sse_events(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        block = block.strip()
        if not block:
            continue
        ev_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev_name, json.loads("\n".join(data_lines))))
    return events


def _register_and_login(tc: TestClient, *, email: str, role: str, airline_code: str | None = None) -> dict[str, str]:
    payload = {
        "full_name": "Stream Test User",
        "email": email,
        "password": "Password123!",
        "role": role,
        **({"airline_code": airline_code} if airline_code else {}),
    }
    resp = tc.post("/api/v1/auth/register", json=payload)
    assert resp.status_code in (200, 201), resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_intent_routing_sse_tokens_and_mongodb_resilience(stream_client: TestClient, monkeypatch):
    s_headers = _register_and_login(
        stream_client, email="staff_stream@airindia.com", role="staff", airline_code="AI"
    )
    p_headers = _register_and_login(
        stream_client, email="pax_stream@example.com", role="passenger"
    )

    # Create booking on AI204 & trigger a 180m delay
    booked = stream_client.post(
        "/api/v1/bookings",
        headers=p_headers,
        json={"flight_ref": "AI204", "connecting_flight_ref": "AI405", "check_in_baggage": True},
    )
    assert booked.status_code in (200, 201), booked.text
    booking_id = booked.json()["id"]

    disrupt = stream_client.post(
        "/api/v1/ops/flights/AI204/disrupt",
        headers=s_headers,
        json={
            "status": "DELAYED",
            "delay_minutes": 180,
            "disruption_reason": "Crew scheduling delay",
        },
    )
    assert disrupt.status_code == 200, disrupt.text

    # Disable network LLM calls for general travel route test -> should skip booking/flight/baggage/OAG
    monkeypatch.setattr(
        "app.agent.providers.llm_provider_manager.build_chat_model",
        lambda *_a, **_kw: (
            None,
            type(
                "C",
                (),
                {
                    "provider": "openrouter",
                    "model": "nvidia/nemotron-3.5-lightning:free",
                    "is_configured": False,
                    "configuration_issue": "test_short_circuit",
                },
            )(),
        ),
    )

    gen = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": booking_id, "message": "What is the best time to visit Japan?"},
    )
    assert gen.status_code == 200
    gen_data = gen.json()
    assert gen_data["intent"] == "GENERAL_TRAVEL_QUESTION"
    assert gen_data["knowledge_scope"] == "GENERAL_TRAVEL"
    assert gen_data["tool_traces"] == []
    assert "passenger_context_retrieval" not in gen_data["workflow_nodes"]

    # Flight status route -> skips OAG near-flight recovery search & policy RAG
    st = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": booking_id, "message": "What is the flight status and gate for my flight?"},
    )
    assert st.status_code == 200
    st_data = st.json()
    assert st_data["intent"] == "FLIGHT_STATUS_QUERY"
    tools_used = {t["tool"] for t in st_data["tool_traces"]}
    assert "get_flight_status" in tools_used
    assert "search_alternative_flights" not in tools_used

    # Simulate MongoDB Atlas unreachable during REBOOK_RECOVERY + stream genuine tokens!
    def _broken_bag(_tag: str):
        raise BaggageStoreUnavailableError("MongoDB Atlas circuit breaker active")

    monkeypatch.setattr(mongo_store, "get_events_by_tag", _broken_bag)

    fake_cfg = type(
        "C",
        (),
        {
            "provider": "openrouter",
            "model": "nvidia/nemotron-3.5-lightning:free",
            "is_configured": True,
            "configuration_issue": None,
        },
    )()
    monkeypatch.setattr(
        "app.agent.providers.llm_provider_manager.build_chat_model",
        lambda *_a, **_kw: (object(), fake_cfg),
    )
    monkeypatch.setattr(
        "app.agent.providers.llm_provider_manager.stream_chat_tokens",
        lambda **_kw: (
            iter(["✈️ ### Recovery Summary\n", "⚠️ Your flight AI204 is delayed. ", "✅ Flight **AI509** is open. 🎯"]),
            fake_cfg,
        ),
    )

    sse_resp = stream_client.post(
        "/api/v1/agent/chat/stream",
        headers=p_headers,
        json={
            "booking_id": booking_id,
            "message": "My flight has been delayed by three hours. Find the earliest alternative and rebook me if a seat is available.",
        },
    )
    assert sse_resp.status_code == 200
    assert sse_resp.headers["content-type"].startswith("text/event-stream")

    parsed = _parse_sse_events(sse_resp.text)
    event_names = [e[0] for e in parsed]
    assert "request_started" in event_names
    assert "intent_detected" in event_names
    assert "node_started" in event_names
    assert "node_completed" in event_names
    assert "tool_started" in event_names
    assert "tool_completed" in event_names
    assert "recovery_recommendation" in event_names
    assert "approval_required" in event_names
    assert event_names.count("assistant_token") == 3
    assert "assistant_message_completed" in event_names

    # Cards & approval controls must be emitted strictly AFTER streamed tokens finish
    last_token_idx = max(i for i, n in enumerate(event_names) if n == "assistant_token")
    assert last_token_idx < event_names.index("recovery_recommendation")
    assert event_names.index("recovery_recommendation") < event_names.index("approval_required")
    assert event_names.index("approval_required") < event_names.index("assistant_message_completed")

    completed = next(d for name, d in parsed if name == "assistant_message_completed")
    resp_obj = completed["response"]
    assert resp_obj["mode"] == "llm"
    assert "AI509" in resp_obj["reply"]
    for bad_emoji in ("✈", "⚠", "✅", "🎯"):
        assert bad_emoji not in resp_obj["reply"]
    assert resp_obj["requires_confirmation"] is True
    assert resp_obj["pending_action"]["target_flight_number"] == "AI509"

    struct = resp_obj["structured_response"]
    assert struct is not None
    alt_fns = [a["flight_number"] for a in struct["alternative_flights"]]
    assert len(alt_fns) == len(set(alt_fns))  # No duplicate alternative flight cards
    assert len(struct["alternative_flights"]) >= 1
    assert struct["baggage_summary"]["available"] is False
    assert any("baggage" in w.lower() for w in struct["partial_warnings"])

    # Execute rebooking via /confirm/stream & verify persisted booking updates to AI509
    confirm_sse = stream_client.post(
        "/api/v1/agent/confirm/stream",
        headers=p_headers,
        json={"thread_id": resp_obj["thread_id"], "approved": True, "booking_id": booking_id},
    )
    assert confirm_sse.status_code == 200
    confirm_events = _parse_sse_events(confirm_sse.text)
    c_names = [e[0] for e in confirm_events]
    assert "action_completed" in c_names
    assert "assistant_message_completed" in c_names
    c_done = next(d for name, d in confirm_events if name == "assistant_message_completed")["response"]
    assert c_done["requires_confirmation"] is False
    assert "AI509" in c_done["reply"]

    updated = stream_client.get(f"/api/v1/bookings/{booking_id}", headers=p_headers).json()
    assert updated["active_flight"]["flight_number"] == "AI509"
    assert updated["booking_status"] == "REBOOKED"


def test_intent_classification_selective_tools_and_followup_context(stream_client: TestClient, monkeypatch):
    # Force fast deterministic fallback so tests run instantaneously and verify exact tool selection
    monkeypatch.setattr(
        "app.agent.providers.llm_provider_manager.build_chat_model",
        lambda *_a, **_kw: (
            None,
            type(
                "C",
                (),
                {
                    "provider": "openrouter",
                    "model": "nvidia/nemotron-3.5-lightning:free",
                    "is_configured": False,
                    "configuration_issue": "test_intent_matrix",
                },
            )(),
        ),
    )

    s_headers = _register_and_login(
        stream_client, email="staff_matrix@airindia.com", role="staff", airline_code="AI"
    )
    p_headers = _register_and_login(
        stream_client, email="pax_matrix@example.com", role="passenger"
    )

    # Book AI612 (ON TIME initially) for testing Scenarios 1, 4, 7 on an on-time flight
    bk = stream_client.post(
        "/api/v1/bookings",
        headers=p_headers,
        json={"flight_ref": "AI612", "check_in_baggage": True},
    )
    assert bk.status_code in (200, 201), bk.text
    bid = bk.json()["id"]

    # 1. Cancellation policy while flight is ON TIME -> AIRLINE_POLICY_QUERY only, NO alternatives
    r1 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "message": "What is Air India's cancellation policy?"},
    ).json()
    assert r1["intent"] == "AIRLINE_POLICY_QUERY"
    assert r1["intents"] == ["AIRLINE_POLICY_QUERY"]
    assert r1["structured_response"]["display_mode"] == "policy"
    assert r1["structured_response"]["alternative_flights"] == []
    assert r1["requires_confirmation"] is False
    t1 = {t["tool"] for t in r1["tool_traces"]}
    assert "search_airline_policies" in t1
    assert "search_alternative_flights" not in t1
    assert "get_baggage_status" not in t1

    # 4. Baggage tracking query -> BAGGAGE_STATUS_QUERY, NO alternatives or policy RAG
    r4 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "message": "Where is my baggage?"},
    ).json()
    assert r4["intent"] == "BAGGAGE_STATUS_QUERY"
    assert r4["structured_response"]["display_mode"] == "baggage"
    assert r4["structured_response"]["alternative_flights"] == []
    assert r4["structured_response"]["baggage_summary"] is not None
    t4 = {t["tool"] for t in r4["tool_traces"]}
    assert "get_baggage_status" in t4
    assert "search_alternative_flights" not in t4
    assert "search_airline_policies" not in t4

    # 7. General travel question -> zero backend booking/flight/policy/recovery tools
    r7 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "message": "How should I pack for a long flight?"},
    ).json()
    assert r7["intent"] == "GENERAL_TRAVEL_QUESTION"
    assert r7["tool_traces"] == []
    assert r7["structured_response"] is None

    # Staff delays AI612 by 180 minutes for Scenarios 2, 3, 5, 6, 8, 9, 10
    disrupt = stream_client.post(
        "/api/v1/ops/flights/AI612/disrupt",
        headers=s_headers,
        json={"status": "DELAYED", "delay_minutes": 180, "disruption_reason": "Technical inspection"},
    )
    assert disrupt.status_code == 200

    # 2. Meal benefits while flight is delayed -> AIRLINE_POLICY_QUERY + VOUCHER_AND_ASSISTANCE_QUERY, NO flight search
    r2 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "message": "Can I get a meal if my flight is delayed?"},
    ).json()
    assert set(r2["intents"]) == {"AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}
    assert r2["structured_response"]["display_mode"] == "policy"
    assert r2["structured_response"]["alternative_flights"] == []
    assert r2["requires_confirmation"] is False
    t2 = {t["tool"] for t in r2["tool_traces"]}
    assert "search_airline_policies" in t2
    assert "check_voucher_eligibility" in t2
    assert "search_alternative_flights" not in t2

    # 3 & 9. Simple status question even when delayed -> FLIGHT_STATUS_QUERY (NO alternatives),
    # then conversational follow-up "What should I do next?" on same thread_id escalates to recovery!
    r3 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "message": "Is my flight delayed?"},
    ).json()
    assert r3["intent"] == "FLIGHT_STATUS_QUERY"
    assert r3["structured_response"]["display_mode"] == "flight_status"
    assert r3["structured_response"]["alternative_flights"] == []
    assert r3["requires_confirmation"] is False
    assert "search_alternative_flights" not in {t["tool"] for t in r3["tool_traces"]}
    tid = r3["thread_id"]

    r9 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "thread_id": tid, "message": "What should I do next?"},
    ).json()
    assert "DELAY_RECOVERY" in r9["intents"]
    assert "ALTERNATIVE_FLIGHT_SEARCH" in r9["intents"]
    assert r9["structured_response"]["display_mode"] == "recovery"
    assert len(r9["structured_response"]["alternative_flights"]) >= 1

    # 10. Follow-up policy question AFTER a recovery conversation on same thread_id -> NO stale recovery cards or approval gate!
    r10 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "thread_id": tid, "message": "What is Air India's cancellation policy?"},
    ).json()
    assert r10["intent"] == "AIRLINE_POLICY_QUERY"
    assert r10["structured_response"]["display_mode"] == "policy"
    assert r10["structured_response"]["alternative_flights"] == []
    assert r10["requires_confirmation"] is False
    assert r10["pending_action"] is None

    # 8. Multi-intent recovery + assistance query
    r8 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={
            "booking_id": bid,
            "message": "My flight is delayed by three hours. Find the earliest alternative flight and explain what assistance I can get.",
        },
    ).json()
    assert r8["intent"] == "MULTI_INTENT_QUERY"
    assert {"DELAY_RECOVERY", "ALTERNATIVE_FLIGHT_SEARCH", "VOUCHER_AND_ASSISTANCE_QUERY"}.issubset(
        set(r8["intents"])
    )
    assert r8["structured_response"]["display_mode"] == "recovery"
    assert len(r8["structured_response"]["alternative_flights"]) >= 1
    assert len(r8["structured_response"]["assistance_options"]) >= 1

    # 5 & 6. Rebooking request -> requires approval before simulated rebooking executes
    r6 = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "message": "Can you rebook me on the earliest available flight?"},
    ).json()
    assert {"REBOOKING_REQUEST", "ALTERNATIVE_FLIGHT_SEARCH"}.issubset(set(r6["intents"]))
    assert r6["requires_confirmation"] is True
    assert r6["pending_action"]["action_type"] == "REBOOK_FLIGHT"


def test_llm_provider_failure_failover_and_lexical_rag_fallback(stream_client: TestClient, monkeypatch):
    from app.agent.embeddings import EmbeddingProviderError, embedding_client
    from app.agent.providers import LLMUpstreamError, llm_provider_manager
    from app.models.entities import Airline, AirlinePolicyChunk, AirlinePolicyDocument
    from app.services.rag_service import retrieve_policy_context

    p_headers = _register_and_login(
        stream_client, email="pax_failover@example.com", role="passenger"
    )
    me_id = stream_client.get("/api/v1/auth/me", headers=p_headers).json()["id"]

    # Seed one active Air India policy chunk directly in the isolated SQLite DB
    with db_manager.SessionLocal() as db:
        ai = db.query(Airline).filter(Airline.code == "AI").first()
        assert ai is not None
        doc = AirlinePolicyDocument(
            airline_id=ai.id,
            airline_code="AI",
            scope="AIRLINE",
            document_name="Air India Delay & Compensation Manual",
            policy_category="DELAY",
            version=1,
            storage_path="/tmp/ai_manual.pdf",
            file_sha256="testsha256",
            uploaded_by_user_id=me_id,
            processing_status="COMPLETED",
            lifecycle_status="ACTIVE",
            is_active=True,
            chunk_count=1,
        )
        db.add(doc)
        db.flush()
        db.add(
            AirlinePolicyChunk(
                document_id=doc.id,
                airline_id=ai.id,
                airline_code="AI",
                scope="AIRLINE",
                policy_version=1,
                policy_category="DELAY",
                source_document_name="Air India Delay & Compensation Manual",
                page_number=2,
                page_range="2",
                chunk_index=0,
                section_heading="Meal & Hotel Entitlements",
                chunk_text="Passengers facing delays over 120 minutes receive meal refreshments and eligible hotel stay.",
                embedding=[0.1] * 1024,
                embedding_model="nvidia/nemotron-3.5-embed-1b:free",
                is_active=True,
            )
        )
        db.commit()

        # Simulate OpenRouter embedding HTTP 429 -> lexical fallback MUST still retrieve Air India manual!
        monkeypatch.setattr(
            embedding_client,
            "embed_query",
            lambda _q: (_ for _ in ()).throw(EmbeddingProviderError("Embedding provider rate limit (HTTP 429)")),
        )
        rag_ai = retrieve_policy_context(
            db,
            query="What benefits do I get when my flight is delayed?",
            booked_airline_code="AI",
            intent="MULTI_INTENT_QUERY",
        )
        assert rag_ai["policy_verified"] is True
        assert len(rag_ai["airline_chunks"]) >= 1
        assert rag_ai["airline_chunks"][0]["airline_code"] == "AI"

        # Airline with zero uploaded documents stays policy_verified=False even under lexical fallback
        rag_ek = retrieve_policy_context(
            db,
            query="What compensation am I entitled to?",
            booked_airline_code="EK",
            intent="AIRLINE_POLICY_QUERY",
        )
        assert rag_ek["policy_verified"] is False
        assert rag_ek["airline_chunks"] == []

    bk = stream_client.post(
        "/api/v1/bookings",
        headers=p_headers,
        json={"flight_ref": "AI204", "check_in_baggage": True},
    ).json()

    # Simulate OpenRouter HTTP 429 AND no Gemini failover -> transparent, honest demo_fallback with error classification
    fake_cfg = type(
        "C",
        (),
        {
            "provider": "openrouter",
            "model": "nvidia/nemotron-3.5-lightning:free",
            "is_configured": True,
            "configuration_issue": None,
        },
    )()
    monkeypatch.setattr(llm_provider_manager, "build_chat_model", lambda *_a, **_kw: (object(), fake_cfg))

    def _raise_429(**_kw):
        raise LLMUpstreamError(
            provider="openrouter",
            model="nvidia/nemotron-3.5-lightning:free",
            category="rate_limit_exceeded",
            http_status=429,
            duration_ms=420,
            message="LLM rate limit exceeded (HTTP 429)",
        )

    monkeypatch.setattr(llm_provider_manager, "stream_chat_tokens", _raise_429)

    sse_fail = stream_client.post(
        "/api/v1/agent/chat/stream",
        headers=p_headers,
        json={"booking_id": bk["id"], "message": "What benefits do I get when my flight is delayed?"},
    )
    assert sse_fail.status_code == 200
    events = _parse_sse_events(sse_fail.text)
    done = next(d for name, d in events if name == "assistant_message_completed")["response"]
    assert done["mode"] == "demo_fallback"
    assert "429" in (done.get("fallback_reason") or "")
    assert done["policy_verified"] is True
    assert "Air India Delay & Compensation Manual" in done["reply"]
    assert any(t["tool"] == "llm_generation" for t in done["tool_traces"])

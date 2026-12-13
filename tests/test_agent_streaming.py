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

    # Typo & hypothetical cancellation benefit query -> must classify as policy+assistance, NOT flight status
    r_typo = stream_client.post(
        "/api/v1/agent/chat",
        headers=p_headers,
        json={"booking_id": bid, "message": "what are the benifit i can get if my flight cancelled"},
    ).json()
    assert set(r_typo["intents"]) == {"AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}
    assert r_typo["structured_response"]["display_mode"] == "policy"
    assert r_typo["structured_response"]["alternative_flights"] == []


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


def test_single_openrouter_call_quota_circuit_breaker_and_caching(stream_client: TestClient, monkeypatch):
    from app.agent.embeddings import embedding_client
    from app.agent.llm_config import LLMConfig
    from app.agent.providers import llm_provider_manager

    llm_provider_manager.reset_quota_state()
    embedding_client.reset_quota_state()

    openrouter_cfg = LLMConfig(
        provider="openrouter",
        model="nvidia/nemotron-3.5-lightning:free",
        api_key="sk-or-test-key-123456",
        base_url="https://openrouter.ai/api/v1",
        timeout_seconds=10.0,
        max_retries=2,
        temperature=0.2,
        is_configured=True,
    )
    monkeypatch.setattr("app.agent.providers.load_llm_config", lambda: openrouter_cfg)
    monkeypatch.setattr("app.agent.providers.load_secondary_google_config", lambda: None)

    http_calls: list[dict] = []

    class _FakeResp:
        def __init__(self, status: int, lines: list[str], headers: dict | None = None, text: str = ""):
            self.status_code = status
            self._lines = lines
            self.headers = headers or {}
            self._text = text

        def read(self) -> bytes:
            return self._text.encode("utf-8")

        def iter_lines(self):
            yield from self._lines

    class _FakeStreamCtx:
        def __init__(self, resp):
            self._resp = resp

        def __enter__(self):
            return self._resp

        def __exit__(self, *_a):
            return False

    class _FakeHttp:
        def stream(self, method: str, url: str, headers: dict, json: dict):
            http_calls.append({"method": method, "url": url, "headers": headers, "json": json})
            if len(http_calls) == 1:
                return _FakeStreamCtx(
                    _FakeResp(
                        200,
                        [
                            'data: {"choices":[{"delta":{"content":"Spring and autumn "}}]}',
                            'data: {"choices":[{"delta":{"content":"are ideal for Japan."}}]}',
                            "data: [DONE]",
                        ],
                    )
                )
            # Second HTTP call returns HTTP 429 with Retry-After -> must NOT retry and must open circuit
            return _FakeStreamCtx(
                _FakeResp(
                    429,
                    [],
                    headers={"Retry-After": "120"},
                    text="Rate limit exceeded: free-models-per-day",
                )
            )

    monkeypatch.setattr(llm_provider_manager, "_http_client", lambda *_a: _FakeHttp())
    monkeypatch.setattr(llm_provider_manager, "build_chat_model", lambda *_a, **_kw: (object(), openrouter_cfg))

    p_headers = _register_and_login(
        stream_client, email="pax_quota@example.com", role="passenger"
    )

    # 1. Single OpenRouter call with X-OpenRouter-Cache: true
    r1 = stream_client.post(
        "/api/v1/agent/chat/stream",
        headers=p_headers,
        json={"message": "What is the best time to visit Japan?"},
    )
    assert r1.status_code == 200
    ev1 = _parse_sse_events(r1.text)
    d1 = next(d for name, d in ev1 if name == "assistant_message_completed")["response"]
    assert d1["mode"] == "llm"
    assert "Spring and autumn are ideal for Japan." in d1["reply"]
    assert len(http_calls) == 1
    assert http_calls[0]["headers"].get("X-OpenRouter-Cache") == "true"

    # 2. Repeated identical query hits backend response cache -> 0 new OpenRouter HTTP requests
    r2 = stream_client.post(
        "/api/v1/agent/chat/stream",
        headers=p_headers,
        json={"message": "What is the best time to visit Japan?"},
    )
    assert r2.status_code == 200
    ev2 = _parse_sse_events(r2.text)
    d2 = next(d for name, d in ev2 if name == "assistant_message_completed")["response"]
    assert d2["mode"] == "llm"
    assert len(http_calls) == 1

    # 3. Distinct prompt hits OpenRouter HTTP 429 -> ZERO retries on 429 + circuit breaker opens immediately
    r3 = stream_client.post(
        "/api/v1/agent/chat/stream",
        headers=p_headers,
        json={"message": "How should I pack for a long flight?"},
    )
    assert r3.status_code == 200
    ev3 = _parse_sse_events(r3.text)
    d3 = next(d for name, d in ev3 if name == "assistant_message_completed")["response"]
    assert d3["mode"] == "demo_fallback"
    assert len(http_calls) == 2  # Exactly 1 attempt, zero 429 retries!
    assert llm_provider_manager.get_quota_metrics()["openrouter_circuit_open"] is True

    # 4. Subsequent prompt during cooldown skips OpenRouter completely (0 wasted HTTP calls)
    r4 = stream_client.post(
        "/api/v1/agent/chat/stream",
        headers=p_headers,
        json={"message": "What are travel tips for jet lag?"},
    )
    assert r4.status_code == 200
    assert len(http_calls) == 2  # Circuit breaker prevented wasted OpenRouter call!

    llm_provider_manager.reset_quota_state()


def test_context_driven_single_llm_10_queries(stream_client: TestClient, monkeypatch):
    """Verify all 10 Section 9 scenarios execute with <=1 LLM call, right tools, and evidence boundaries."""
    import json
    from datetime import datetime, timedelta, timezone

    from app.agent.embeddings import embedding_client
    from app.agent.providers import LLMConfig, llm_provider_manager
    from app.models.entities import Airline, AirlinePolicyChunk, AirlinePolicyDocument, Flight

    p_headers = _register_and_login(
        stream_client, email="pax_10q@example.com", role="passenger"
    )
    me_id = stream_client.get("/api/v1/auth/me", headers=p_headers).json()["id"]

    # Seed AI509 (ON_TIME), AI204 (DELAYED +180m) + alternative AI909 + Air India & IndiGo policies
    with db_manager.SessionLocal() as db:
        ai = db.query(Airline).filter(Airline.code == "AI").first()
        ig = db.query(Airline).filter(Airline.code == "6E").first()
        assert ai is not None and ig is not None

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        f509 = db.query(Flight).filter(Flight.flight_number == "AI509").first()
        if f509 is None:
            f509 = Flight(
                airline_id=ai.id,
                airline_code="AI",
                airline_name=ai.name,
                flight_number="AI509",
                origin_code="TRV",
                destination_code="DEL",
                scheduled_departure=now + timedelta(hours=3),
                estimated_departure=now + timedelta(hours=3),
                scheduled_arrival=now + timedelta(hours=6),
                estimated_arrival=now + timedelta(hours=6),
                status="ON_TIME",
                delay_minutes=0,
                gate="B2",
                terminal="T1",
                available_seats=12,
                total_seats=180,
                aircraft_type="A320",
            )
            db.add(f509)
        else:
            f509.status = "ON_TIME"
            f509.delay_minutes = 0

        f204 = db.query(Flight).filter(Flight.flight_number == "AI204").first()
        if f204 is not None:
            f204.status = "DELAYED"
            f204.delay_minutes = 180
            f204.estimated_departure = f204.scheduled_departure + timedelta(hours=3)
            f204.estimated_arrival = f204.scheduled_arrival + timedelta(hours=3)

        for airline, doc_name, cat, heading, text in [
            (
                ai,
                "Air India Disruption Manual",
                "CANCELLATION",
                "Cancellation Compensation & Refund",
                "If Air India cancels a flight within 24 hours of departure, passengers receive a full refund or free rebooking, plus meal refreshments and hotel stay where overnight transfer applies.",
            ),
            (
                ai,
                "Air India Baggage Policy",
                "BAGGAGE",
                "Missing or Delayed Baggage PIR",
                "If your checked baggage has not arrived, report to the Baggage Service Counter before leaving the arrivals hall to file a Property Irregularity Report (PIR) and claim interim expense assistance.",
            ),
            (
                ig,
                "IndiGo Passenger Manual",
                "CANCELLATION",
                "IndiGo Cancellation & Delay Benefits",
                "IndiGo provides full refund or alternate IndiGo flight on cancellation and complimentary refreshments after 2+ hour delay.",
            ),
        ]:
            doc = AirlinePolicyDocument(
                airline_id=airline.id,
                airline_code=airline.code,
                scope="AIRLINE",
                document_name=doc_name,
                storage_path=f"local://{airline.code}/{cat}.pdf",
                file_sha256=f"sha-{airline.code}-{cat}",
                uploaded_by_user_id=me_id,
                version=1,
                policy_category=cat,
                lifecycle_status="ACTIVE",
                is_active=True,
                processing_status="COMPLETED",
                chunk_count=1,
            )
            db.add(doc)
            db.flush()
            db.add(
                AirlinePolicyChunk(
                    airline_id=airline.id,
                    airline_code=airline.code,
                    scope="AIRLINE",
                    document_id=doc.id,
                    source_document_name=doc_name,
                    policy_version=1,
                    chunk_index=0,
                    page_number=1,
                    page_range="1",
                    section_heading=heading,
                    policy_category=cat,
                    chunk_text=text,
                    embedding=[0.1] * 1024,
                    embedding_model="nvidia/nemotron-3.5-embed-1b:free",
                    is_active=True,
                )
            )
        db.commit()

    # Create booking on AI509 (ON_TIME) for tests 1-9
    b509 = stream_client.post(
        "/api/v1/bookings",
        headers=p_headers,
        json={"flight_ref": "AI509", "check_in_baggage": True},
    )
    assert b509.status_code in (200, 201), b509.text
    bid509 = b509.json()["id"]

    llm_calls: list[dict[str, object]] = []
    spy_cfg = LLMConfig(
        provider="openrouter",
        model="nvidia/nemotron-3.5-lightning:free",
        api_key="test-key",
        base_url="https://openrouter.ai/api/v1",
        timeout_seconds=10.0,
        max_retries=0,
        temperature=0.2,
        is_configured=True,
    )

    def _spy_invoke(*, system_prompt: str, user_prompt: str, **_kw):
        # Parse Context: {...} JSON passed into build_compact_prompt
        ctx = {}
        marker = "Grounded context (compact JSON):\n"
        if marker in user_prompt:
            ctx_part = user_prompt.split(marker, 1)[1].split("\n\nAnswer the passenger's actual question", 1)[0]
            ctx = json.loads(ctx_part)
        llm_calls.append({"system": system_prompt, "user_prompt": user_prompt, "ctx": ctx})
        return f"Grounded reply ({ctx.get('evidence_boundaries', {}).get('query_mode', 'LIVE')})", spy_cfg

    llm_provider_manager.reset_quota_state()
    embedding_client.reset_quota_state()
    monkeypatch.setattr(embedding_client, "embed_texts", lambda texts, **_kw: [[0.1] * 1024 for _ in texts])
    monkeypatch.setattr(llm_provider_manager, "build_chat_model", lambda *_a, **_kw: (object(), spy_cfg))
    monkeypatch.setattr(llm_provider_manager, "invoke_chat", _spy_invoke)

    def _ask(msg: str, bid: str | None = bid509, tid: str | None = None):
        before = len(llm_calls)
        payload = {"message": msg}
        if bid:
            payload["booking_id"] = bid
        if tid:
            payload["thread_id"] = tid
        resp = stream_client.post("/api/v1/agent/chat", headers=p_headers, json=payload)
        assert resp.status_code == 200
        delta = len(llm_calls) - before
        assert delta <= 1, f"Expected <=1 LLM call for '{msg}', got {delta}"
        return resp.json(), llm_calls[-1]["ctx"] if delta == 1 else None

    # 1. Cancellation benefits
    r1, ctx1 = _ask("What are the benefits I can get if my flight is cancelled?")
    assert {"AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}.issubset(set(r1["intents"]))
    assert r1["policy_verified"] is True
    assert ctx1["evidence_boundaries"]["query_mode"] == "HYPOTHETICAL_POLICY_CHECK"
    assert "search_alternative_flights" not in {t["tool"] for t in r1["tool_traces"]}

    # 2. Typo phrasing ("benifit")
    r2, _ = _ask("what are the benifit i can get if my flight cancelled")
    assert set(r2["intents"]) == {"AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}
    assert r2["policy_verified"] is True

    # 3. ON_TIME flight + hypothetical cancellation ("What if it gets cancelled?")
    r3, ctx3 = _ask("My flight AI509 is on time. What if it gets cancelled?")
    assert "AIRLINE_POLICY_QUERY" in r3["intents"]
    assert r3["policy_verified"] is True
    assert ctx3["evidence_boundaries"]["query_mode"] == "HYPOTHETICAL_POLICY_CHECK"
    assert "ON_TIME" in ctx3["evidence_boundaries"]["authoritative_live_flight"]
    assert "search_alternative_flights" not in {t["tool"] for t in r3["tool_traces"]}

    # 4. Specific flight status even when booking_id is omitted
    r4, ctx4 = _ask("What is the current status of AI509?", bid=None)
    assert r4["intent"] == "FLIGHT_STATUS_QUERY"
    assert ctx4["current_flight"]["flight_number"] == "AI509"
    assert "search_airline_policies" not in {t["tool"] for t in r4["tool_traces"]}

    # 5. Delayed flight + hotel eligibility (checks policy & eligibility, no wasteful alternatives search)
    r5, _ = _ask("My flight is delayed. Can I get a hotel?")
    assert {"AIRLINE_POLICY_QUERY", "VOUCHER_AND_ASSISTANCE_QUERY"}.issubset(set(r5["intents"]))
    assert "search_alternative_flights" not in {t["tool"] for t in r5["tool_traces"]}

    # 6. Multi-airline policy comparison
    r6, ctx6 = _ask("Compare IndiGo and Air India cancellation policies.")
    assert r6["intent"] == "AIRLINE_POLICY_QUERY"
    assert r6["knowledge_scope"] == "CROSS_AIRLINE_COMPARISON"
    assert {"AI", "6E"}.issubset({c["airline_code"] for c in ctx6["policy_chunks"]})
    assert "search_alternative_flights" not in {t["tool"] for t in r6["tool_traces"]}

    # 7. Delayed journey recovery search (on AI204)
    b204_resp = stream_client.post(
        "/api/v1/bookings",
        headers=p_headers,
        json={"flight_ref": "AI204", "check_in_baggage": True},
    )
    assert b204_resp.status_code in (200, 201), b204_resp.text
    bid204 = b204_resp.json()["id"]
    r7, _ = _ask("Find the earliest alternative flight for my delayed journey.", bid=bid204)
    assert "ALTERNATIVE_FLIGHT_SEARCH" in r7["intents"]
    assert r7["structured_response"]["display_mode"] == "recovery"
    assert len(r7["structured_response"]["alternative_flights"]) >= 1

    # 8. Missing baggage ("My baggage has not arrived. What should I do?") -> baggage + policy in parallel!
    r8, _ = _ask("My baggage has not arrived. What should I do?", bid=bid204)
    assert set(r8["intents"]) == {"BAGGAGE_STATUS_QUERY", "AIRLINE_POLICY_QUERY"}
    t8 = {t["tool"] for t in r8["tool_traces"]}
    assert "get_baggage_status" in t8
    assert "search_airline_policies" in t8
    assert "search_alternative_flights" not in t8
    assert r8["policy_verified"] is True

    # 9. Conditional refund query
    r9, ctx9 = _ask("Can I get a refund if the airline cancels my flight?")
    assert "AIRLINE_POLICY_QUERY" in r9["intents"]
    assert ctx9["evidence_boundaries"]["query_mode"] == "HYPOTHETICAL_POLICY_CHECK"

    # 10. Combined 3-part multi-intent query + conversation history carry-over check
    r10, _ = _ask(
        "Is my flight AI204 delayed, what benefits do I get if it is cancelled, and what is my earliest rebooking option?",
        bid=bid204,
        tid=r7["thread_id"],
    )
    assert r10["intent"] == "MULTI_INTENT_QUERY"
    assert {"REBOOKING_REQUEST", "ALTERNATIVE_FLIGHT_SEARCH", "AIRLINE_POLICY_QUERY"}.issubset(
        set(r10["intents"])
    )
    # Second follow-up checks conversation_history passed to LLM context
    _, ctx_followup = _ask("Thank you, which seat is open?", bid=bid204, tid=r10["thread_id"])
    if ctx_followup is not None:
        assert len(ctx_followup.get("conversation_history", [])) >= 2

    # Verify telemetry endpoint reports rag & token metrics
    st = stream_client.get("/api/v1/agent/status").json()
    assert "rag" in st and st["rag"]["retrievals"] >= 1
    assert st["quota"]["approx_input_tokens"] > 0
    assert st["quota"]["approx_output_tokens"] > 0
    llm_provider_manager.reset_quota_state()

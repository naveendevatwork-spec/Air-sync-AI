"""Automated tests for Airline Policy PDF Knowledge Base, pgvector RAG, and Context-Aware Assistant."""

from __future__ import annotations

import hashlib
import math
import sys
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.embeddings import EmbeddingProviderError  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, db_manager  # noqa: E402
from app.core.seed import seed_database  # noqa: E402
from app.integrations.mongodb_store import mongo_store  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import AirlinePolicyChunk, AirlinePolicyDocument  # noqa: E402


def _make_pdf_bytes(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((48, 64), text, fontsize=11)
    out = doc.tobytes()
    doc.close()
    return out


def _deterministic_test_vector(text: str, dims: int = 1024) -> list[float]:
    vec = [0.0] * dims
    tokens = [t.strip(".,:;()[]").lower() for t in text.split() if len(t) >= 3]
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


@pytest.fixture(scope="module")
def rag_client(tmp_path_factory):
    import os

    tmp_dir = tmp_path_factory.mktemp("airsync_rag_test")
    prev_fallback = os.environ.get("ALLOW_LOCAL_BAGGAGE_FALLBACK")
    prev_storage = os.environ.get("POLICY_STORAGE_DIR")
    os.environ["ALLOW_LOCAL_BAGGAGE_FALLBACK"] = "true"
    os.environ["POLICY_STORAGE_DIR"] = (tmp_dir / "policies").as_posix()
    get_settings.cache_clear()
    mongo_store._local_path = tmp_dir / "baggage_rag_test.json"
    mongo_store._local_path.write_text("[]", encoding="utf-8")
    mongo_store._init_store()

    # Isolate tests in a temporary SQLite test DB so Supabase Cloud data is never dropped/modified
    orig_engine = db_manager.engine
    orig_session_local = db_manager.SessionLocal
    test_engine = create_engine(
        f"sqlite:///{(tmp_dir / 'airsync_rag_test.db').as_posix()}",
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
    if prev_storage is None:
        os.environ.pop("POLICY_STORAGE_DIR", None)
    else:
        os.environ["POLICY_STORAGE_DIR"] = prev_storage
    get_settings.cache_clear()
    mongo_store._init_store()


def _register(client: TestClient, email: str, name: str, role: str, airline_code: str | None = None) -> str:
    payload = {"email": email, "full_name": name, "password": "Password@123", "role": role}
    if role == "staff":
        payload["airline_code"] = airline_code
    r = client.post("/api/v1/auth/register", json=payload)
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


def test_policy_upload_isolation_versioning_and_airline_rag(rag_client: TestClient, monkeypatch):
    # Use deterministic vector embeddings for fast repeatable chunk/vector tests, while preserving live LLM/fallback
    monkeypatch.setattr(
        "app.agent.embeddings.embedding_client.embed_texts",
        lambda texts, **_kw: [_deterministic_test_vector(t) for t in texts],
    )
    monkeypatch.setattr(
        "app.agent.embeddings.embedding_client.embed_query",
        lambda q: _deterministic_test_vector(q),
    )

    indigo_staff = _register(rag_client, "rag.6e@test.ai", "IndiGo Policy Lead", "staff", "6E")
    airindia_staff = _register(rag_client, "rag.ai@test.ai", "Air India Policy Lead", "staff", "AI")
    akasa_staff = _register(rag_client, "rag.qp@test.ai", "Akasa Ops", "staff", "QP")

    pax_indigo = _register(rag_client, "pax.6e@test.ai", "Riya Nair", "passenger")
    pax_airindia = _register(rag_client, "pax.ai@test.ai", "Vikram Rao", "passenger")
    pax_akasa = _register(rag_client, "pax.qp@test.ai", "Kiran Das", "passenger")

    h_6e = {"Authorization": f"Bearer {indigo_staff}"}
    h_ai = {"Authorization": f"Bearer {airindia_staff}"}
    h_qp = {"Authorization": f"Bearer {akasa_staff}"}
    hp_6e = {"Authorization": f"Bearer {pax_indigo}"}
    hp_ai = {"Authorization": f"Bearer {pax_airindia}"}
    hp_qp = {"Authorization": f"Bearer {pax_akasa}"}

    # 1. IndiGo staff uploads v1 IndiGo Delay & Cancellation Policy PDF
    indigo_pdf_v1 = _make_pdf_bytes(
        [
            "Section 1 Delay Benefits\n"
            "IndiGo passengers delayed over 120 minutes receive a complimentary Plan B snack box and 6E Prime voucher up to INR 500.\n"
            "Section 2 Cancellation Policy\n"
            "IndiGo offers zero-fee Plan B rebooking within 7 days or full refund to Credit Shell.",
        ]
    )
    up_6e_1 = rag_client.post(
        "/api/v1/ops/policies/upload",
        headers=h_6e,
        data={
            "policy_category": "DELAY",
            "document_name": "IndiGo Passenger Charter",
            "effective_date": "2026-01-01",
            "scope": "AIRLINE",
            "activate_on_success": "true",
        },
        files={"file": ("indigo_v1.pdf", indigo_pdf_v1, "application/pdf")},
    )
    assert up_6e_1.status_code == 201, up_6e_1.text
    doc_6e_v1 = up_6e_1.json()
    assert doc_6e_v1["version"] == 1
    assert doc_6e_v1["processing_status"] == "COMPLETED"
    assert doc_6e_v1["lifecycle_status"] == "ACTIVE"
    assert doc_6e_v1["is_active"] is True
    assert doc_6e_v1["chunk_count"] >= 1

    # 2. Cross-airline tenant isolation: Air India staff CANNOT inspect, activate, archive, or download IndiGo policy
    assert rag_client.get(f"/api/v1/ops/policies/{doc_6e_v1['id']}", headers=h_ai).status_code == 403
    assert rag_client.post(f"/api/v1/ops/policies/{doc_6e_v1['id']}/archive", headers=h_ai).status_code == 403
    assert rag_client.post(f"/api/v1/ops/policies/{doc_6e_v1['id']}/activate", headers=h_ai).status_code == 403
    assert rag_client.get(f"/api/v1/ops/policies/{doc_6e_v1['id']}/download", headers=h_ai).status_code == 403

    # 3. Failed upload of v2 (bad PDF content / embedding failure) MUST preserve v1 as ACTIVE!
    monkeypatch.setattr(
        "app.services.policy_service.embedding_client.embed_texts",
        lambda *_a, **_kw: (_ for _ in ()).throw(EmbeddingProviderError("Simulated Nemotron outage")),
    )
    fail_up = rag_client.post(
        "/api/v1/ops/policies/upload",
        headers=h_6e,
        data={
            "policy_category": "DELAY",
            "document_name": "IndiGo Passenger Charter",
            "effective_date": "2026-02-01",
            "scope": "AIRLINE",
            "activate_on_success": "true",
        },
        files={"file": ("indigo_v2_fail.pdf", indigo_pdf_v1, "application/pdf")},
    )
    assert fail_up.status_code == 201
    assert fail_up.json()["processing_status"] == "FAILED"
    assert fail_up.json()["is_active"] is False

    # Restore embed_texts and verify v1 is STILL ACTIVE
    monkeypatch.setattr(
        "app.services.policy_service.embedding_client.embed_texts",
        lambda texts, **_kw: [_deterministic_test_vector(t) for t in texts],
    )
    assert rag_client.get(f"/api/v1/ops/policies/{doc_6e_v1['id']}", headers=h_6e).json()["document"]["is_active"] is True

    # 4. Upload valid IndiGo v3 -> archives v1 automatically and activates v3
    indigo_pdf_v3 = _make_pdf_bytes(
        [
            "Section 1 IndiGo Delay Benefits\n"
            "IndiGo passengers experiencing delays over 120 minutes receive Plan B free rescheduling plus INR 650 refreshment voucher.\n"
            "Section 2 Cancellation Refund\n"
            "IndiGo cancellations qualify for free alternate 6E flight or full refund within 5 business days.",
        ]
    )
    up_6e_3 = rag_client.post(
        "/api/v1/ops/policies/upload",
        headers=h_6e,
        data={
            "policy_category": "DELAY",
            "document_name": "IndiGo Passenger Charter",
            "effective_date": "2026-03-01",
            "scope": "AIRLINE",
            "activate_on_success": "true",
        },
        files={"file": ("indigo_v3.pdf", indigo_pdf_v3, "application/pdf")},
    )
    assert up_6e_3.status_code == 201
    doc_6e_v3 = up_6e_3.json()
    assert doc_6e_v3["version"] == 3
    assert doc_6e_v3["is_active"] is True
    assert rag_client.get(f"/api/v1/ops/policies/{doc_6e_v1['id']}", headers=h_6e).json()["document"]["lifecycle_status"] == "ARCHIVED"

    # Test Rollback back to v1 and back to v3
    rb = rag_client.post(f"/api/v1/ops/policies/{doc_6e_v1['id']}/activate", headers=h_6e)
    assert rb.status_code == 200 and rb.json()["is_active"] is True
    assert rag_client.get(f"/api/v1/ops/policies/{doc_6e_v3['id']}", headers=h_6e).json()["document"]["is_active"] is False
    assert rag_client.post(f"/api/v1/ops/policies/{doc_6e_v3['id']}/activate", headers=h_6e).status_code == 200

    # 5. Upload Air India policy + Shared DGCA Regulatory baseline
    ai_pdf = _make_pdf_bytes(
        [
            "Section 1 Air India Delay & Lounge Policy\n"
            "Air India Maharaja Club members and delayed AI passengers over 90 minutes receive meal vouchers and Star Alliance partner rebooking.\n"
            "Section 2 Air India Cancellation Rules\n"
            "Air India provides complimentary hotel stay for overnight delays exceeding 180 minutes.",
        ]
    )
    dgca_pdf = _make_pdf_bytes(
        [
            "DGCA CAR Section 3 Series M Part IV Passenger Rights\n"
            "Minimum statutory meals and refreshments for block time delays over 2 hours, and hotel accommodation if delayed over 24 hours.",
        ]
    )
    assert rag_client.post(
        "/api/v1/ops/policies/upload",
        headers=h_ai,
        data={"policy_category": "DELAY", "document_name": "Air India Disruption Policy", "effective_date": "2026-01-15", "scope": "AIRLINE"},
        files={"file": ("ai_policy.pdf", ai_pdf, "application/pdf")},
    ).status_code == 201
    assert rag_client.post(
        "/api/v1/ops/policies/upload",
        headers=h_qp,
        data={"policy_category": "REGULATORY_DGCA", "document_name": "DGCA Passenger Charter", "effective_date": "2025-12-01", "scope": "REGULATORY"},
        files={"file": ("dgca.pdf", dgca_pdf, "application/pdf")},
    ).status_code == 201

    # 6. Create passenger bookings: IndiGo (6E442), Air India (AI204), Akasa (QP1401)
    b_6e = rag_client.post("/api/v1/bookings", headers=hp_6e, json={"flight_ref": "6E442", "check_in_baggage": False}).json()
    b_ai = rag_client.post("/api/v1/bookings", headers=hp_ai, json={"flight_ref": "AI204", "check_in_baggage": False}).json()
    b_qp = rag_client.post("/api/v1/bookings", headers=hp_qp, json={"flight_ref": "QP1401", "check_in_baggage": False}).json()

    # Force demo fallback mode cleanly for fast deterministic content checks on RAG citations
    monkeypatch.setattr(
        "app.agent.providers.llm_provider_manager.build_chat_model",
        lambda *_a, **_kw: (None, type("C", (), {"provider": "openrouter", "model": "nvidia/nemotron-3.5-lightning:free", "is_configured": False, "configuration_issue": "test_rag_grounding"})()),
    )

    # IndiGo passenger asks about delay benefits -> ONLY IndiGo (+ DGCA) cited, NEVER Air India
    chat_6e = rag_client.post(
        "/api/v1/agent/chat",
        headers=hp_6e,
        json={"booking_id": b_6e["id"], "message": "What benefits can I get if my flight is delayed?"},
    )
    assert chat_6e.status_code == 200
    d_6e = chat_6e.json()
    assert d_6e["knowledge_scope"] == "AIRLINE_POLICY"
    assert d_6e["active_airline_code"] == "6E"
    assert d_6e["policy_verified"] is True
    airline_codes_cited = {s["airline_code"] for s in d_6e["policy_sources"] if s["scope"] == "AIRLINE"}
    assert airline_codes_cited == {"6E"}
    assert "Plan B" in d_6e["reply"]
    assert "Maharaja Club" not in d_6e["reply"]

    # Air India passenger asks same question -> ONLY Air India (+ DGCA) cited, NEVER IndiGo
    chat_ai = rag_client.post(
        "/api/v1/agent/chat",
        headers=hp_ai,
        json={"booking_id": b_ai["id"], "message": "What benefits can I get if my flight is delayed?"},
    ).json()
    assert chat_ai["knowledge_scope"] == "AIRLINE_POLICY"
    assert chat_ai["active_airline_code"] == "AI"
    assert {s["airline_code"] for s in chat_ai["policy_sources"] if s["scope"] == "AIRLINE"} == {"AI"}
    assert "Maharaja Club" in chat_ai["reply"]

    # Explicit cross-airline comparison -> retrieves BOTH 6E and AI while keeping passenger booking 6E!
    chat_cmp = rag_client.post(
        "/api/v1/agent/chat",
        headers=hp_6e,
        json={"booking_id": b_6e["id"], "message": "Compare IndiGo and Air India cancellation policies."},
    ).json()
    assert chat_cmp["knowledge_scope"] == "CROSS_AIRLINE_COMPARISON"
    assert chat_cmp["active_airline_code"] == "6E"
    cmp_codes = {s["airline_code"] for s in chat_cmp["policy_sources"] if s["scope"] == "AIRLINE"}
    assert {"6E", "AI"}.issubset(cmp_codes)

    # General travel question -> uses general travel knowledge, no bogus policy/rebooking gate
    chat_gen = rag_client.post(
        "/api/v1/agent/chat",
        headers=hp_6e,
        json={"booking_id": b_6e["id"], "message": "What is the best time to visit Japan?"},
    ).json()
    assert chat_gen["knowledge_scope"] == "GENERAL_TRAVEL"
    assert chat_gen["requires_confirmation"] is False
    assert "spring" in chat_gen["reply"].lower()

    # Akasa Air has NO uploaded airline policy -> policy_verified=False, must NOT hallucinate Akasa policy
    chat_qp = rag_client.post(
        "/api/v1/agent/chat",
        headers=hp_qp,
        json={"booking_id": b_qp["id"], "message": "What compensation am I entitled to under Akasa policy?"},
    ).json()
    assert chat_qp["policy_verified"] is False
    assert "could not verify" in chat_qp["reply"].lower() or "no active uploaded policy" in chat_qp["reply"].lower()

    # Verify raw pgvector chunks stored in DB directly
    with db_manager.SessionLocal() as db:
        docs_count = db.query(AirlinePolicyDocument).count()
        chunks_count = db.query(AirlinePolicyChunk).filter(AirlinePolicyChunk.is_active.is_(True)).count()
        assert docs_count >= 5
        assert chunks_count >= 3

"""Airline-specific pgvector RAG retrieval and query scope classification."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from typing import Any

from app.agent.embeddings import EmbeddingProviderError, embedding_client
from app.integrations.redis_cache import cache_manager
from app.models.entities import (
    Airline,
    AirlinePolicyChunk,
    AirlinePolicyDocument,
    AuditLog,
)
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_RAG_STATS_LOCK = threading.Lock()
_RAG_STATS = {"retrievals": 0, "cache_hits": 0, "lexical_fallbacks": 0}


def get_rag_stats() -> dict[str, int]:
    with _RAG_STATS_LOCK:
        return dict(_RAG_STATS)


def _infer_policy_categories(query: str) -> set[str]:
    low = query.lower()
    cats: set[str] = set()
    if any(w in low for w in ("cancel", "cancelled", "canceled", "cancellation")):
        cats.add("CANCELLATION")
    if any(w in low for w in ("delay", "delayed", "late")):
        cats.add("DELAY")
    if any(w in low for w in ("refund", "money back", "reimburse")):
        cats.add("REFUND")
    if any(w in low for w in ("rebook", "reroute", "alternate", "alternative")):
        cats.add("REBOOKING")
    if any(w in low for w in ("meal", "hotel", "lounge", "voucher", "benefit", "benifit")):
        cats.add("VOUCHER_BENEFITS")
    if any(w in low for w in ("bag", "baggage", "luggage", "missing", "lost")):
        cats.add("BAGGAGE")
    return cats

POLICY_ENTITLEMENT_KEYWORDS = (
    "policy",
    "policies",
    "benefit",
    "benefits",
    "entitle",
    "entitlement",
    "compensation",
    "compensate",
    "refund",
    "delay",
    "delayed",
    "cancel",
    "cancelled",
    "cancellation",
    "voucher",
    "meal",
    "hotel",
    "lounge",
    "rebook",
    "reroute",
    "baggage",
    "luggage",
    "allowance",
    "dgca",
    "rule",
    "rules",
    "miss",
    "missed",
    "connection",
    "rights",
    "benifit",
    "benifits",
    "cancelation",
    "perks",
)

GENERAL_TRAVEL_HINTS = (
    "best time to visit",
    "how should i pack",
    "what to pack",
    "packing",
    "difference between a direct flight and a connecting flight",
    "difference between direct and connecting",
    "visa requirement",
    "jet lag",
    "currency",
    "weather in",
    "places to visit",
    "tourist",
)

COMPARISON_HINTS = (
    "compare",
    "comparison",
    "versus",
    "vs",
    "instead",
    "other airline",
    "if i flew",
    "if i fly",
    "difference between",
)


def _detect_mentioned_airlines(db: Session, message: str) -> list[Airline]:
    low = f" {message.lower()} "
    airlines = db.query(Airline).filter(Airline.is_active.is_(True)).all()
    matched: list[Airline] = []
    for a in airlines:
        name_low = a.name.lower()
        code_low = a.code.lower()
        # Match full airline name, primary first word if distinctive (>=5 chars, e.g. "indigo", "akasa", "spicejet", "emirates"), or explicit airline code
        words = [w for w in re.split(r"\s+", name_low) if len(w) >= 5 and w != "airlines"]
        name_hit = name_low in low or any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)
        code_hit = bool(re.search(rf"\b{re.escape(code_low)}\b", low)) and not (
            code_low == "ai" and " ai " in low and "air india" not in low
        )
        if name_hit or code_hit:
            matched.append(a)
    return matched


def classify_rag_query(
    db: Session,
    *,
    message: str,
    booked_airline_code: str | None,
    intent: str,
) -> dict[str, Any]:
    """Classify query into AIRLINE_POLICY, CROSS_AIRLINE_COMPARISON, GENERAL_TRAVEL, or BOOKING_OPERATIONS."""
    low = message.lower()
    mentioned = _detect_mentioned_airlines(db, message)
    mentioned_codes = [a.code for a in mentioned]

    is_policy_or_entitlement = any(k in low for k in POLICY_ENTITLEMENT_KEYWORDS) or intent in {
        "AIRLINE_POLICY_QUERY",
        "VOUCHER_AND_ASSISTANCE_QUERY",
        "DELAY_RECOVERY",
        "CANCELLATION_RECOVERY",
        "REBOOKING_REQUEST",
        "MULTI_INTENT_QUERY",
        "REBOOK_RECOVERY",
        "VOUCHER_INQUIRY",
        "BAGGAGE_STATUS",
        "BAGGAGE_STATUS_QUERY",
    }
    has_other_airline = bool(
        booked_airline_code and any(c != booked_airline_code for c in mentioned_codes)
    )
    wants_comparison = any(h in low for h in COMPARISON_HINTS) and (
        len(mentioned_codes) >= 2 or has_other_airline
    )

    if wants_comparison or (has_other_airline and is_policy_or_entitlement):
        target_codes = list(dict.fromkeys(mentioned_codes))
        if booked_airline_code and booked_airline_code not in target_codes:
            target_codes.insert(0, booked_airline_code)
        return {
            "knowledge_scope": "CROSS_AIRLINE_COMPARISON",
            "target_airline_codes": target_codes,
            "include_regulatory": is_policy_or_entitlement,
        }

    if not is_policy_or_entitlement and (
        any(h in low for h in GENERAL_TRAVEL_HINTS)
        or (not mentioned_codes and "my flight" not in low and "my booking" not in low and "pnr" not in low)
    ):
        # Double-check whether passenger is asking about their trip status/gate/terminal
        if intent in {"AIRPORT_INFO", "FLIGHT_STATUS_QUERY", "PASSENGER_BOOKING_QUERY"} or any(
            w in low for w in ("gate", "terminal", "flight status", "my trip", "seat")
        ):
            return {
                "knowledge_scope": "BOOKING_OPERATIONS",
                "target_airline_codes": [booked_airline_code] if booked_airline_code else [],
                "include_regulatory": False,
            }
        return {
            "knowledge_scope": "GENERAL_TRAVEL",
            "target_airline_codes": [],
            "include_regulatory": False,
        }

    return {
        "knowledge_scope": "AIRLINE_POLICY",
        "target_airline_codes": [booked_airline_code] if booked_airline_code else mentioned_codes,
        "include_regulatory": True,
    }


def _cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


def _search_chunks_in_db(
    db: Session,
    *,
    query_vec: list[float],
    airline_code: str | None,
    scope: str,
    top_k: int,
) -> list[dict[str, Any]]:
    is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"

    q = (
        db.query(AirlinePolicyChunk, AirlinePolicyDocument)
        .join(
            AirlinePolicyDocument,
            AirlinePolicyChunk.document_id == AirlinePolicyDocument.id,
        )
        .filter(
            AirlinePolicyChunk.is_active.is_(True),
            AirlinePolicyDocument.is_active.is_(True),
            AirlinePolicyDocument.lifecycle_status == "ACTIVE",
            AirlinePolicyDocument.processing_status == "COMPLETED",
            AirlinePolicyChunk.scope == scope,
        )
    )
    if scope == "AIRLINE" and airline_code:
        q = q.filter(AirlinePolicyChunk.airline_code == airline_code.upper())

    if is_pg:
        dist_expr = AirlinePolicyChunk.embedding.cosine_distance(query_vec)
        rows = q.add_columns(dist_expr.label("distance")).order_by(dist_expr.asc()).limit(top_k).all()
        results: list[dict[str, Any]] = []
        for chunk, doc, dist in rows:
            sim = round(max(0.0, min(1.0, 1.0 - float(dist or 0.0))), 4)
            results.append(
                {
                    "chunk_id": chunk.id,
                    "document_id": doc.id,
                    "document_name": doc.document_name,
                    "airline_code": chunk.airline_code,
                    "scope": chunk.scope,
                    "version": doc.version,
                    "policy_category": chunk.policy_category,
                    "effective_date": doc.effective_date,
                    "page_range": chunk.page_range,
                    "section_heading": chunk.section_heading,
                    "chunk_text": chunk.chunk_text,
                    "similarity_score": sim,
                }
            )
        return results

    # Fallback python cosine ranking (SQLite dev/test only)
    cat_hints = _infer_policy_categories("")
    rows_raw = q.all()
    scored: list[tuple[float, AirlinePolicyChunk, AirlinePolicyDocument]] = []
    for chunk, doc in rows_raw:
        emb = chunk.embedding if isinstance(chunk.embedding, list) else []
        sim = _cosine_sim(query_vec, emb) if emb else 0.0
        if chunk.policy_category in cat_hints:
            sim += 0.03
        scored.append((sim, chunk, doc))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "chunk_id": chunk.id,
            "document_id": doc.id,
            "document_name": doc.document_name,
            "airline_code": chunk.airline_code,
            "scope": chunk.scope,
            "version": doc.version,
            "policy_category": chunk.policy_category,
            "effective_date": doc.effective_date,
            "page_range": chunk.page_range,
            "section_heading": chunk.section_heading,
            "chunk_text": chunk.chunk_text,
            "similarity_score": round(max(0.0, sim), 4),
        }
        for sim, chunk, doc in scored[:top_k]
    ]


def _search_chunks_lexical(
    db: Session,
    *,
    query: str,
    airline_code: str | None,
    scope: str,
    top_k: int,
) -> list[dict[str, Any]]:
    """Tenant-isolated keyword ranking fallback when embedding provider is unavailable."""
    q = (
        db.query(AirlinePolicyChunk, AirlinePolicyDocument)
        .join(
            AirlinePolicyDocument,
            AirlinePolicyChunk.document_id == AirlinePolicyDocument.id,
        )
        .filter(
            AirlinePolicyChunk.is_active.is_(True),
            AirlinePolicyDocument.is_active.is_(True),
            AirlinePolicyDocument.lifecycle_status == "ACTIVE",
            AirlinePolicyDocument.processing_status == "COMPLETED",
            AirlinePolicyChunk.scope == scope,
        )
    )
    if scope == "AIRLINE" and airline_code:
        q = q.filter(AirlinePolicyChunk.airline_code == airline_code.upper())

    rows = q.all()
    if not rows:
        return []

    cat_hints = _infer_policy_categories(query)
    tokens = set(re.findall(r"[a-z]{3,}", query.lower()))
    synonyms = {
        "benefit": {"meal", "hotel", "lounge", "compensation", "refund", "voucher", "assistance"},
        "benefits": {"meal", "hotel", "lounge", "compensation", "refund", "voucher", "assistance"},
        "benifit": {"meal", "hotel", "lounge", "compensation", "refund", "voucher", "assistance"},
        "benifits": {"meal", "hotel", "lounge", "compensation", "refund", "voucher", "assistance"},
        "delayed": {"delay", "disruption", "alternate", "hotel", "meal", "refund", "rebook"},
        "delay": {"delayed", "disruption", "alternate", "hotel", "meal", "refund"},
        "cancel": {"cancellation", "refund", "rebook", "alternate"},
        "cancels": {"cancellation", "refund", "rebook", "alternate"},
        "cancelled": {"cancellation", "refund", "rebook", "alternate"},
        "baggage": {"bag", "luggage", "missing", "delayed", "delivery", "compensation", "pir"},
    }
    expanded = set(tokens)
    for tok in tokens:
        expanded.update(synonyms.get(tok, ()))

    scored: list[tuple[float, AirlinePolicyChunk, AirlinePolicyDocument]] = []
    for chunk, doc in rows:
        hay_head = (chunk.section_heading or "").lower()
        hay_body = (chunk.chunk_text or "").lower()
        score = 1.5 if chunk.policy_category in cat_hints else 0.0
        for kw in expanded:
            if kw in hay_head:
                score += 2.5
            if kw in hay_body:
                score += 1.0
        scored.append((score, chunk, doc))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "chunk_id": chunk.id,
            "document_id": doc.id,
            "document_name": doc.document_name,
            "airline_code": chunk.airline_code,
            "scope": chunk.scope,
            "version": doc.version,
            "policy_category": chunk.policy_category,
            "effective_date": doc.effective_date,
            "page_range": chunk.page_range,
            "section_heading": chunk.section_heading,
            "chunk_text": chunk.chunk_text,
            "similarity_score": round(min(0.95, 0.35 + 0.05 * sc), 4),
        }
        for sc, chunk, doc in scored[:top_k]
    ]


def _active_policy_fingerprint(
    db: Session, target_codes: list[str], include_regulatory: bool
) -> str:
    q = db.query(
        AirlinePolicyDocument.airline_code,
        AirlinePolicyDocument.id,
        AirlinePolicyDocument.version,
    ).filter(
        AirlinePolicyDocument.is_active.is_(True),
        AirlinePolicyDocument.lifecycle_status == "ACTIVE",
        AirlinePolicyDocument.processing_status == "COMPLETED",
    )
    rows = q.all()
    relevant = sorted(
        f"{ac}:{did}:v{ver}"
        for ac, did, ver in rows
        if (ac in target_codes) or (include_regulatory and ac == "DGCA")
    )
    raw = "|".join(relevant) or "none"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def retrieve_policy_context(
    db: Session,
    *,
    query: str,
    booked_airline_code: str | None,
    intent: str,
    top_k_per_airline: int = 4,
) -> dict[str, Any]:
    """Perform airline-isolated pgvector retrieval + policy cache + lexical fallback."""
    plan = classify_rag_query(
        db,
        message=query,
        booked_airline_code=booked_airline_code,
        intent=intent,
    )
    scope_mode = plan["knowledge_scope"]
    target_codes: list[str] = plan["target_airline_codes"]

    if scope_mode == "GENERAL_TRAVEL" or not target_codes:
        return {
            "knowledge_scope": scope_mode,
            "target_airline_codes": target_codes,
            "policy_verified": False,
            "airline_chunks": [],
            "regulatory_chunks": [],
            "policy_sources": [],
            "retrieval_error": None,
        }

    with _RAG_STATS_LOCK:
        _RAG_STATS["retrievals"] += 1

    # Tenant & version-isolated cache check avoids repeated embedding calls on similar policy queries
    fingerprint = _active_policy_fingerprint(db, target_codes, bool(plan["include_regulatory"]))
    q_norm = " ".join(query.strip().lower().split())
    cache_raw = f"{fingerprint}:{scope_mode}:{','.join(target_codes)}:{q_norm}"
    cache_key = f"rag:ctx:{hashlib.sha256(cache_raw.encode()).hexdigest()[:24]}"
    cached_res = cache_manager.get_json(cache_key)
    if isinstance(cached_res, dict) and "airline_chunks" in cached_res:
        with _RAG_STATS_LOCK:
            _RAG_STATS["cache_hits"] += 1
        return cached_res

    retrieval_warning: str | None = None
    query_vec: list[float] | None = None
    try:
        query_vec = embedding_client.embed_query(query)
    except EmbeddingProviderError as exc:
        with _RAG_STATS_LOCK:
            _RAG_STATS["lexical_fallbacks"] += 1
        logger.warning(
            "Embedding provider unavailable (%s); falling back to tenant-isolated PostgreSQL lexical search.",
            exc,
        )
        retrieval_warning = str(exc)

    airline_chunks: list[dict[str, Any]] = []
    for code in target_codes:
        if query_vec is not None:
            airline_chunks.extend(
                _search_chunks_in_db(
                    db,
                    query_vec=query_vec,
                    airline_code=code,
                    scope="AIRLINE",
                    top_k=top_k_per_airline,
                )
            )
        else:
            airline_chunks.extend(
                _search_chunks_lexical(
                    db,
                    query=query,
                    airline_code=code,
                    scope="AIRLINE",
                    top_k=top_k_per_airline,
                )
            )

    regulatory_chunks: list[dict[str, Any]] = []
    if plan["include_regulatory"]:
        if query_vec is not None:
            regulatory_chunks = _search_chunks_in_db(
                db,
                query_vec=query_vec,
                airline_code=None,
                scope="REGULATORY",
                top_k=2,
            )
        else:
            regulatory_chunks = _search_chunks_lexical(
                db,
                query=query,
                airline_code=None,
                scope="REGULATORY",
                top_k=2,
            )

    # Deduplicate sources cleanly by (document_id, section_heading, page_range)
    seen_sources: set[tuple[str, str, str]] = set()
    citations: list[dict[str, Any]] = []
    for ch in [*airline_chunks, *regulatory_chunks]:
        key = (ch["document_id"], ch["section_heading"], ch["page_range"])
        if key in seen_sources:
            continue
        seen_sources.add(key)
        citations.append(
            {
                "document_id": ch["document_id"],
                "document_name": ch["document_name"],
                "airline_code": ch["airline_code"],
                "scope": ch["scope"],
                "version": ch["version"],
                "policy_category": ch["policy_category"],
                "page_range": ch["page_range"],
                "section_heading": ch["section_heading"],
                "effective_date": ch["effective_date"],
                "similarity_score": ch["similarity_score"],
            }
        )

    primary_hits = (
        [c for c in airline_chunks if c["airline_code"] == booked_airline_code]
        if booked_airline_code and scope_mode == "AIRLINE_POLICY"
        else airline_chunks
    )
    policy_verified = len(primary_hits) > 0

    result_payload = {
        "knowledge_scope": scope_mode,
        "target_airline_codes": target_codes,
        "policy_verified": policy_verified,
        "airline_chunks": airline_chunks,
        "regulatory_chunks": regulatory_chunks,
        "policy_sources": citations,
        "retrieval_error": retrieval_warning,
    }
    if policy_verified or regulatory_chunks:
        cache_manager.set_json(cache_key, result_payload, ttl_seconds=300)
    return result_payload


def record_rag_audit_log(
    db: Session,
    *,
    user_id: str,
    user_role: str,
    airline_id: str | None,
    pnr: str | None,
    knowledge_scope: str,
    policy_sources: list[dict[str, Any]],
) -> None:
    docs_desc = ", ".join(
        f"{s['airline_code']}:{s['document_name']}(v{s['version']})" for s in policy_sources[:5]
    )
    db.add(
        AuditLog(
            actor_id=user_id,
            actor_role=user_role,
            airline_id=airline_id,
            action="AI_RAG_ADVISORY",
            resource_type="rag_policy",
            resource_id=pnr or "GENERAL",
            details=f"scope={knowledge_scope}; sources=[{docs_desc}]",
        )
    )
    db.commit()

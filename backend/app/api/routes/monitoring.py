"""System health, Prometheus metrics, and Kafka/event-bus observability routes."""

from __future__ import annotations

from app.agent.providers import llm_provider_manager
from app.core.database import db_manager
from app.integrations.kafka_bus import event_bus
from app.integrations.legacy_soap_adapter import legacy_soap_adapter
from app.integrations.mongodb_store import mongo_store
from app.integrations.oag_client import oag_client
from app.integrations.redis_cache import cache_manager
from app.integrations.websocket_hub import ws_hub
from app.monitoring.metrics import metrics_recorder
from fastapi import APIRouter, Response

router = APIRouter(tags=["Observability & Monitoring"])


@router.get("/monitoring/health")
def system_health():
    return {
        "status": "healthy",
        "databases": {
            "relational": db_manager.check_health(),
            "mongodb": mongo_store.check_health(),
            "redis": cache_manager.check_health(),
        },
        "streaming": event_bus.check_health(),
        "legacy_soap": legacy_soap_adapter.check_health(),
        "oag_flight_data": oag_client.check_health(),
        "llm_agent": llm_provider_manager.check_status(),
        "websocket_connections": ws_hub.active_count(),
    }


@router.get("/monitoring/metrics-summary")
def metrics_summary():
    return {
        "metrics": metrics_recorder.snapshot(),
        "health": system_health(),
    }


@router.get("/monitoring/events")
def recent_streaming_events(limit: int = 40):
    return {
        "mode": event_bus.mode,
        "events": event_bus.recent_events(limit=limit),
    }


@router.get("/metrics")
def prometheus_metrics():
    return Response(
        content=metrics_recorder.prometheus_payload(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )

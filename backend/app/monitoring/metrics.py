"""Real application observability using Prometheus metrics and live counters."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

from prometheus_client import Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "airsync_http_requests_total",
    "Total HTTP API requests",
    ["method", "path", "status"],
)
HTTP_REQUEST_LATENCY = Histogram(
    "airsync_http_request_duration_seconds",
    "HTTP API latency in seconds",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
HTTP_ERRORS_TOTAL = Counter(
    "airsync_http_errors_total",
    "Total HTTP 5xx/4xx error responses",
    ["method", "path", "status"],
)

BOOKING_REBOOK_TOTAL = Counter(
    "airsync_rebooking_total",
    "Flight rebooking attempts by outcome",
    ["outcome"],
)
REDIS_CACHE_OPS = Counter(
    "airsync_redis_cache_ops_total",
    "Cache operations",
    ["result"],  # hit, miss, set, invalidate
)
KAFKA_EVENTS_PROCESSED = Counter(
    "airsync_kafka_events_total",
    "Kafka/event-bus events published and consumed",
    ["topic", "stage"],  # published, consumed, failed
)
AGENT_TOOL_CALLS = Counter(
    "airsync_agent_tool_calls_total",
    "LangGraph agent tool invocations",
    ["tool_name", "status"],
)
LEGACY_SOAP_LATENCY = Histogram(
    "airsync_legacy_soap_duration_seconds",
    "Legacy SOAP adapter call latency",
    ["operation", "status"],
)
ACTIVE_WS_CONNECTIONS = Gauge(
    "airsync_active_websocket_connections",
    "Active WebSocket connections",
)


class MetricsRecorder:
    """Thread-safe in-process mirror of real Prometheus metrics for the Operations UI."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_at = time.time()
        self.total_requests = 0
        self.error_requests = 0
        self.latencies_ms: deque[float] = deque(maxlen=500)
        self.booking_success = 0
        self.booking_failure = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.events_published = 0
        self.events_consumed = 0
        self.events_failed = 0
        self.agent_tool_calls = 0
        self.legacy_calls = 0
        self.legacy_errors = 0
        self.legacy_latencies_ms: deque[float] = deque(maxlen=200)
        self.recent_logs: deque[dict[str, Any]] = deque(maxlen=100)

    def record_http(self, method: str, path: str, status_code: int, duration_s: float) -> None:
        HTTP_REQUESTS_TOTAL.labels(method=method, path=path, status=str(status_code)).inc()
        HTTP_REQUEST_LATENCY.labels(method=method, path=path).observe(duration_s)
        if status_code >= 400:
            HTTP_ERRORS_TOTAL.labels(method=method, path=path, status=str(status_code)).inc()

        with self._lock:
            self.total_requests += 1
            if status_code >= 400:
                self.error_requests += 1
            self.latencies_ms.append(round(duration_s * 1000.0, 2))

    def record_rebooking(self, success: bool) -> None:
        BOOKING_REBOOK_TOTAL.labels(outcome="success" if success else "failure").inc()
        with self._lock:
            if success:
                self.booking_success += 1
            else:
                self.booking_failure += 1

    def record_cache(self, result: str) -> None:
        REDIS_CACHE_OPS.labels(result=result).inc()
        with self._lock:
            if result == "hit":
                self.cache_hits += 1
            elif result == "miss":
                self.cache_misses += 1

    def record_event(self, topic: str, stage: str) -> None:
        KAFKA_EVENTS_PROCESSED.labels(topic=topic, stage=stage).inc()
        with self._lock:
            if stage == "published":
                self.events_published += 1
            elif stage == "consumed":
                self.events_consumed += 1
            elif stage == "failed":
                self.events_failed += 1

    def record_agent_tool(self, tool_name: str, ok: bool) -> None:
        AGENT_TOOL_CALLS.labels(tool_name=tool_name, status="ok" if ok else "error").inc()
        with self._lock:
            self.agent_tool_calls += 1

    def record_legacy_call(self, operation: str, ok: bool, duration_s: float) -> None:
        LEGACY_SOAP_LATENCY.labels(operation=operation, status="ok" if ok else "error").observe(
            duration_s
        )
        with self._lock:
            self.legacy_calls += 1
            if not ok:
                self.legacy_errors += 1
            self.legacy_latencies_ms.append(round(duration_s * 1000.0, 2))

    def add_log(self, level: str, component: str, message: str, meta: dict[str, Any] | None = None) -> None:
        with self._lock:
            self.recent_logs.appendleft(
                {
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "level": level,
                    "component": component,
                    "message": message,
                    "meta": meta or {},
                }
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            lats = list(self.latencies_ms)
            avg_lat = round(sum(lats) / len(lats), 2) if lats else 0.0
            sorted_lats = sorted(lats)
            p95_lat = (
                sorted_lats[min(len(sorted_lats) - 1, int(len(sorted_lats) * 0.95))]
                if sorted_lats
                else 0.0
            )
            leg_lats = list(self.legacy_latencies_ms)
            avg_leg = round(sum(leg_lats) / len(leg_lats), 2) if leg_lats else 0.0
            cache_total = self.cache_hits + self.cache_misses
            hit_rate = round((self.cache_hits / cache_total) * 100.0, 1) if cache_total else 0.0
            error_rate = (
                round((self.error_requests / self.total_requests) * 100.0, 2)
                if self.total_requests
                else 0.0
            )
            return {
                "uptime_seconds": int(time.time() - self.started_at),
                "api": {
                    "total_requests": self.total_requests,
                    "error_requests": self.error_requests,
                    "error_rate_percent": error_rate,
                    "avg_latency_ms": avg_lat,
                    "p95_latency_ms": p95_lat,
                },
                "bookings": {
                    "success": self.booking_success,
                    "failure": self.booking_failure,
                },
                "cache": {
                    "hits": self.cache_hits,
                    "misses": self.cache_misses,
                    "hit_rate_percent": hit_rate,
                },
                "events": {
                    "published": self.events_published,
                    "consumed": self.events_consumed,
                    "failed": self.events_failed,
                    "backlog": max(0, self.events_published - self.events_consumed),
                },
                "agent": {
                    "tool_calls": self.agent_tool_calls,
                },
                "legacy_soap": {
                    "calls": self.legacy_calls,
                    "errors": self.legacy_errors,
                    "avg_latency_ms": avg_leg,
                },
                "recent_logs": list(self.recent_logs)[:25],
            }

    @staticmethod
    def prometheus_payload() -> bytes:
        return generate_latest()


metrics_recorder = MetricsRecorder()

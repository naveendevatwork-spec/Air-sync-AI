"""FastAPI observability & rate-limiting middleware."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from app.monitoring.metrics import metrics_recorder
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


class RateLimitAndObservabilityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_requests_per_minute: int = 240) -> None:
        super().__init__(app)
        self.max_rpm = max_requests_per_minute
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        client_ip = request.client.host if request.client else "unknown"
        path = request.url.path

        # Skip rate limit for health/metrics/ws
        if not path.startswith("/metrics") and not path.startswith("/ws"):
            now = time.time()
            q = self._buckets[client_ip]
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) >= self.max_rpm:
                metrics_recorder.record_http(request.method, path, 429, 0.001)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please wait briefly and retry."},
                )
            q.append(now)

        started = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed = time.perf_counter() - started
            metrics_recorder.record_http(request.method, path, response.status_code, elapsed)
            return response
        except Exception as exc:
            elapsed = time.perf_counter() - started
            metrics_recorder.record_http(request.method, path, 500, elapsed)
            metrics_recorder.add_log("ERROR", "API", f"Unhandled error on {path}: {exc}")
            raise

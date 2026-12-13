"""Redis cache client with TTL, explicit invalidation, real metrics, and memory fallback."""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

import redis
from app.core.config import get_settings
from app.monitoring.metrics import metrics_recorder

logger = logging.getLogger(__name__)


class CacheManager:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._lock = threading.Lock()
        self._client: redis.Redis | None = None
        self._memory: dict[str, tuple[float, str]] = {}
        self.mode = "uninitialized"
        self.last_error: str | None = None
        self._init_redis()

    def _init_redis(self) -> None:
        try:
            client = redis.Redis.from_url(
                self.settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=1.2,
                socket_timeout=1.2,
            )
            client.ping()
            self._client = client
            self.mode = "redis"
            self.last_error = None
            logger.info("Connected to Redis cache at %s.", self.settings.REDIS_URL)
        except Exception as exc:
            self._client = None
            self.mode = "memory_fallback"
            self.last_error = str(exc)
            logger.warning("Redis unavailable (%s). Using in-process TTL cache fallback.", exc)

    def get_json(self, key: str) -> Any | None:
        if self.mode == "redis" and self._client is not None:
            try:
                raw = self._client.get(key)
                if raw is None:
                    metrics_recorder.record_cache("miss")
                    return None
                metrics_recorder.record_cache("hit")
                return json.loads(raw)
            except Exception as exc:
                logger.warning("Redis get failed (%s), falling back to memory.", exc)

        with self._lock:
            entry = self._memory.get(key)
            if not entry:
                metrics_recorder.record_cache("miss")
                return None
            expires_at, raw = entry
            if time.time() > expires_at:
                del self._memory[key]
                metrics_recorder.record_cache("miss")
                return None
            metrics_recorder.record_cache("hit")
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 45) -> None:
        raw = json.dumps(value, default=str)
        metrics_recorder.record_cache("set")
        if self.mode == "redis" and self._client is not None:
            try:
                self._client.setex(key, ttl_seconds, raw)
                return
            except Exception as exc:
                logger.warning("Redis set failed (%s), storing in memory.", exc)

        with self._lock:
            self._memory[key] = (time.time() + ttl_seconds, raw)

    def invalidate(self, *prefixes: str) -> int:
        metrics_recorder.record_cache("invalidate")
        removed = 0
        if self.mode == "redis" and self._client is not None:
            try:
                for prefix in prefixes:
                    keys = list(self._client.scan_iter(match=f"{prefix}*"))
                    if keys:
                        removed += int(self._client.delete(*keys))
            except Exception as exc:
                logger.warning("Redis invalidate failed: %s", exc)

        with self._lock:
            to_del = [k for k in self._memory if any(k.startswith(p) for p in prefixes)]
            for k in to_del:
                del self._memory[k]
                removed += 1
        return removed

    def check_health(self) -> dict[str, Any]:
        if self.mode == "redis" and self._client is not None:
            try:
                self._client.ping()
                return {
                    "connected": True,
                    "mode": "redis",
                    "fallback_active": False,
                    "error": None,
                }
            except Exception as exc:
                return {
                    "connected": False,
                    "mode": "redis",
                    "fallback_active": True,
                    "error": str(exc),
                }
        return {
            "connected": True,
            "mode": self.mode,
            "fallback_active": True,
            "error": self.last_error,
        }


cache_manager = CacheManager()

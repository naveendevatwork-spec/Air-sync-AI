"""Apache Kafka event bus with async local worker queue fallback and idempotency."""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from app.core.config import get_settings
from app.monitoring.metrics import metrics_recorder

logger = logging.getLogger(__name__)

TOPICS = [
    "flight-events",
    "booking-events",
    "voucher-events",
    "baggage-events",
    "passenger-notifications",
]

EventHandler = Callable[[dict[str, Any]], Awaitable[None]]


class KafkaEventBus:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.mode = "uninitialized"
        self.last_error: str | None = None
        self.queue: asyncio.Queue[dict[str, Any]] | None = None
        self.handlers: dict[str, list[EventHandler]] = {t: [] for t in TOPICS}
        self.processed_ids: set[str] = set()
        self.event_log: deque[dict[str, Any]] = deque(maxlen=150)
        self._worker_task: asyncio.Task | None = None
        self._producer = None
        self._running = False

    def _probe_kafka_tcp(self) -> bool:
        if not self.settings.KAFKA_ENABLED:
            return False
        first = self.settings.KAFKA_BOOTSTRAP_SERVERS.split(",")[0].strip()
        if ":" not in first:
            return False
        host, port_str = first.rsplit(":", 1)
        try:
            with socket.create_connection((host, int(port_str)), timeout=0.8):
                return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def register_handler(self, topic: str, handler: EventHandler) -> None:
        self.handlers.setdefault(topic, []).append(handler)

    async def start(self) -> None:
        if self._running:
            return
        self.queue = asyncio.Queue()
        self._running = True

        if self._probe_kafka_tcp():
            try:
                from aiokafka import AIOKafkaProducer  # type: ignore

                self._producer = AIOKafkaProducer(
                    bootstrap_servers=self.settings.KAFKA_BOOTSTRAP_SERVERS
                )
                await self._producer.start()
                self.mode = "kafka"
                self.last_error = None
                logger.info("Connected to Kafka broker at %s", self.settings.KAFKA_BOOTSTRAP_SERVERS)
            except Exception as exc:
                self._producer = None
                self.mode = "local_async_bus_fallback"
                self.last_error = str(exc)
                logger.warning("Kafka client unavailable (%s); using local async event bus.", exc)
        else:
            self.mode = "local_async_bus_fallback"
            logger.info("Kafka broker not reachable locally; using async in-process event bus.")

        self._worker_task = asyncio.create_task(self._consume_loop(), name="airsync-event-worker")

    async def stop(self) -> None:
        self._running = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        if self._producer:
            await self._producer.stop()

    async def publish(
        self,
        topic: str,
        event_type: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        event_id = idempotency_key or str(uuid.uuid4())
        envelope = {
            "event_id": event_id,
            "topic": topic,
            "event_type": event_type,
            "payload": payload,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "PUBLISHED",
            "retries": 0,
        }

        if self._producer is not None:
            try:
                await self._producer.send_and_wait(
                    topic, json.dumps(envelope, default=str).encode("utf-8")
                )
            except Exception as exc:
                logger.warning("Kafka publish failed (%s); routing to local queue.", exc)

        metrics_recorder.record_event(topic, "published")
        metrics_recorder.add_log(
            "INFO",
            "KafkaBus",
            f"Published {event_type} to {topic}",
            {"event_id": event_id},
        )
        self.event_log.appendleft(envelope)

        if self.queue is not None:
            await self.queue.put(envelope)
        else:
            # Direct execution fallback when called outside FastAPI lifespan (e.g. unit tests)
            await self._dispatch(envelope)
        return envelope

    async def _consume_loop(self) -> None:
        assert self.queue is not None
        while self._running:
            envelope = await self.queue.get()
            try:
                await self._dispatch(envelope)
            finally:
                self.queue.task_done()

    async def _dispatch(self, envelope: dict[str, Any]) -> None:
        event_id = envelope["event_id"]
        topic = envelope["topic"]
        if event_id in self.processed_ids:
            envelope["status"] = "DEDUPLICATED"
            return

        for attempt in range(3):
            try:
                for handler in self.handlers.get(topic, []):
                    await handler(envelope)
                self.processed_ids.add(event_id)
                envelope["status"] = "CONSUMED"
                metrics_recorder.record_event(topic, "consumed")
                return
            except Exception as exc:
                envelope["retries"] = attempt + 1
                logger.warning(
                    "Event handler failed for %s (attempt %d): %s", event_id, attempt + 1, exc
                )
                await asyncio.sleep(0.05)

        envelope["status"] = "FAILED"
        metrics_recorder.record_event(topic, "failed")

    def recent_events(self, limit: int = 40) -> list[dict[str, Any]]:
        return list(self.event_log)[:limit]

    def check_health(self) -> dict[str, Any]:
        return {
            "connected": self._running,
            "mode": self.mode,
            "fallback_active": self.mode != "kafka",
            "worker_alive": bool(self._worker_task and not self._worker_task.done()),
            "topics": TOPICS,
            "error": self.last_error if self.mode != "kafka" else None,
        }


event_bus = KafkaEventBus()

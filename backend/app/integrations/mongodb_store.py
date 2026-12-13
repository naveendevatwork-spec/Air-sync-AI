"""MongoDB Atlas document store for cloud-shared baggage scan events."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import certifi
from app.core.config import ROOT_DIR, get_settings
from pymongo import ASCENDING, MongoClient
from pymongo.errors import PyMongoError

logger = logging.getLogger(__name__)

_URI_CREDS_RE = re.compile(r"(mongodb(?:\+srv)?://)([^:@/\s]+):([^@/\s]+)@")


class BaggageStoreUnavailableError(RuntimeError):
    """Raised when cloud MongoDB Atlas is unavailable and local fallback is disabled."""


def _sanitize_error(msg: str) -> str:
    return _URI_CREDS_RE.sub(r"\1***:***@", msg)


def _is_placeholder_uri(uri: str) -> bool:
    clean = uri.strip()
    if not clean:
        return True
    lowered = clean.lower()
    return (
        "<username>" in lowered
        or "<password>" in lowered
        or "<cluster>" in lowered
        or "your_mongodb" in lowered
    )


class BaggageMongoStore:
    """Stores baggage scan events in MongoDB Atlas (with explicit-only dev fallback)."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._lock = threading.Lock()
        self.mode = "uninitialized"
        self.last_error: str | None = None
        self._last_failure_at: float = 0.0
        self._retry_cooldown_seconds: float = 45.0
        self._client: MongoClient | None = None
        self._collection = None
        self._local_path = Path(ROOT_DIR) / "backend" / "airsync_baggage_local.json"
        self._init_store()

    def _allow_local_fallback(self) -> bool:
        return (
            bool(self.settings.ALLOW_LOCAL_BAGGAGE_FALLBACK)
            and self.settings.APP_ENV.lower() != "production"
        )

    def _init_store(self) -> None:
        self.settings = get_settings()
        uri = self.settings.MONGODB_URI.strip()
        db_name = self.settings.effective_mongodb_db
        self._last_failure_at = 0.0

        if _is_placeholder_uri(uri):
            self._client = None
            self._collection = None
            reason = "MONGODB_URI is not configured with a MongoDB Atlas connection string."
            if self._allow_local_fallback():
                self._enable_local_fallback(reason)
            else:
                self.mode = "unavailable"
                self.last_error = reason
                self._last_failure_at = time.monotonic()
                logger.warning("MongoDB Atlas unavailable: %s", reason)
            return

        try:
            client_kwargs: dict[str, Any] = {
                "serverSelectionTimeoutMS": self.settings.MONGODB_TIMEOUT_MS,
                "connectTimeoutMS": self.settings.MONGODB_TIMEOUT_MS,
                "socketTimeoutMS": self.settings.MONGODB_TIMEOUT_MS,
                "maxPoolSize": 10,
                "retryWrites": True,
            }
            if uri.startswith("mongodb+srv://") or "mongodb.net" in uri.lower():
                client_kwargs["tls"] = True
                client_kwargs["tlsCAFile"] = certifi.where()

            client = MongoClient(uri, **client_kwargs)
            client.admin.command("ping")
            db = client[db_name]
            col = db["baggage_events"]
            col.create_index([("id", ASCENDING)], unique=True)
            col.create_index([("baggage_tag", ASCENDING), ("timestamp", ASCENDING)])
            col.create_index([("pnr", ASCENDING)])
            col.create_index([("airline_id", ASCENDING)])
            self._client = client
            self._collection = col
            self.mode = (
                "mongodb_atlas"
                if uri.startswith("mongodb+srv://") or ".mongodb.net" in uri.lower()
                else "mongodb"
            )
            self.last_error = None
            self._last_failure_at = 0.0
            logger.info("Connected to %s baggage store (db=%s).", self.mode, db_name)
        except Exception as exc:
            safe_err = _sanitize_error(str(exc))
            self._client = None
            self._collection = None
            if self._allow_local_fallback():
                self._enable_local_fallback(safe_err)
            else:
                self.mode = "unavailable"
                self.last_error = safe_err
                self._last_failure_at = time.monotonic()
                logger.error("MongoDB Atlas connection failed (cooldown %ss): %s", int(self._retry_cooldown_seconds), safe_err)

    def _enable_local_fallback(self, reason: str) -> None:
        self.mode = "local_json_fallback"
        self.last_error = reason
        if not self._local_path.exists():
            self._local_path.write_text("[]", encoding="utf-8")
        logger.warning(
            "ALLOW_LOCAL_BAGGAGE_FALLBACK=true; using local dev JSON store at %s (%s).",
            self._local_path,
            reason,
        )

    def _ensure_ready(self) -> None:
        if self.mode in {"mongodb_atlas", "mongodb"} and self._collection is not None:
            return
        if self.mode == "local_json_fallback" and self._allow_local_fallback():
            return
        # Fast-fail during cooldown after connection failure instead of blocking 5s per request
        if (
            self._last_failure_at > 0
            and (time.monotonic() - self._last_failure_at) < self._retry_cooldown_seconds
        ):
            raise BaggageStoreUnavailableError(
                self.last_error or "MongoDB Atlas baggage store is temporarily unavailable."
            )
        with self._lock:
            if self.mode in {"mongodb_atlas", "mongodb"} and self._collection is not None:
                return
            if (
                self._last_failure_at > 0
                and (time.monotonic() - self._last_failure_at) < self._retry_cooldown_seconds
            ):
                raise BaggageStoreUnavailableError(
                    self.last_error or "MongoDB Atlas baggage store is temporarily unavailable."
                )
            if not _is_placeholder_uri(self.settings.MONGODB_URI):
                self._init_store()
        if self.mode in {"mongodb_atlas", "mongodb"} and self._collection is not None:
            return
        if self.mode == "local_json_fallback" and self._allow_local_fallback():
            return
        raise BaggageStoreUnavailableError(
            self.last_error or "MongoDB Atlas baggage store is not connected."
        )

    def _read_local(self) -> list[dict[str, Any]]:
        if not self._local_path.exists():
            return []
        try:
            return json.loads(self._local_path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _write_local(self, docs: list[dict[str, Any]]) -> None:
        self._local_path.write_text(json.dumps(docs, indent=2), encoding="utf-8")

    def insert_scan_event(
        self,
        *,
        baggage_tag: str,
        pnr: str,
        flight_number: str,
        stage: str,
        location: str,
        scanner_id: str,
        notes: str,
        airline_id: str | None = None,
        airline_code: str | None = None,
        airport_code: str | None = None,
        terminal: str | None = None,
        timestamp: str | None = None,
        transfer_flight_number: str | None = None,
        metadata: dict[str, Any] | None = None,
        event_id: str | None = None,
        is_simulated: bool = True,
    ) -> dict[str, Any]:
        self._ensure_ready()
        doc = {
            "id": event_id or str(uuid.uuid4()),
            "baggage_tag": baggage_tag,
            "pnr": pnr,
            "airline_id": airline_id,
            "airline_code": airline_code,
            "flight_number": flight_number,
            "stage": stage,
            "location": location,
            "airport_code": airport_code.upper() if airport_code else None,
            "terminal": terminal,
            "scanner_id": scanner_id,
            "notes": notes,
            "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
            "transfer_flight_number": transfer_flight_number,
            "is_simulated": is_simulated,
            "metadata": metadata or {},
        }
        if self.mode in {"mongodb_atlas", "mongodb"} and self._collection is not None:
            try:
                self._collection.update_one(
                    {"id": doc["id"]},
                    {"$setOnInsert": {**doc}},
                    upsert=True,
                )
                return doc
            except PyMongoError as exc:
                safe_err = _sanitize_error(str(exc))
                self.last_error = safe_err
                raise BaggageStoreUnavailableError(
                    f"Failed to write baggage event to MongoDB Atlas: {safe_err}"
                ) from exc

        with self._lock:
            docs = self._read_local()
            if not any(d.get("id") == doc["id"] for d in docs):
                docs.append(doc)
                self._write_local(docs)
        return doc

    def get_events_by_tag(self, baggage_tag: str) -> list[dict[str, Any]]:
        self._ensure_ready()
        if self.mode in {"mongodb_atlas", "mongodb"} and self._collection is not None:
            try:
                cursor = self._collection.find({"baggage_tag": baggage_tag}, {"_id": 0}).sort(
                    "timestamp", ASCENDING
                )
                return list(cursor)
            except PyMongoError as exc:
                safe_err = _sanitize_error(str(exc))
                self.last_error = safe_err
                raise BaggageStoreUnavailableError(
                    f"Failed to read baggage events from MongoDB Atlas: {safe_err}"
                ) from exc

        with self._lock:
            docs = [d for d in self._read_local() if d.get("baggage_tag") == baggage_tag]
        return sorted(docs, key=lambda d: d.get("timestamp", ""))

    def get_all_events(self) -> list[dict[str, Any]]:
        self._ensure_ready()
        if self.mode in {"mongodb_atlas", "mongodb"} and self._collection is not None:
            try:
                cursor = self._collection.find({}, {"_id": 0}).sort("timestamp", ASCENDING)
                return list(cursor)
            except PyMongoError as exc:
                safe_err = _sanitize_error(str(exc))
                self.last_error = safe_err
                raise BaggageStoreUnavailableError(
                    f"Failed to read baggage events from MongoDB Atlas: {safe_err}"
                ) from exc

        with self._lock:
            docs = self._read_local()
        return sorted(docs, key=lambda d: d.get("timestamp", ""))

    def check_health(self) -> dict[str, Any]:
        uri = self.settings.MONGODB_URI.strip()
        is_srv = uri.startswith("mongodb+srv://")
        db_name = self.settings.effective_mongodb_db

        if self.mode in {"mongodb_atlas", "mongodb"} and self._client is not None:
            try:
                self._client.admin.command("ping")
                return {
                    "connected": True,
                    "mode": self.mode,
                    "fallback_active": False,
                    "database": db_name,
                    "tls_srv": is_srv,
                    "error": None,
                }
            except Exception as exc:
                safe_err = _sanitize_error(str(exc))
                return {
                    "connected": False,
                    "mode": self.mode,
                    "fallback_active": False,
                    "database": db_name,
                    "tls_srv": is_srv,
                    "error": safe_err,
                }

        if self.mode == "local_json_fallback":
            return {
                "connected": True,
                "mode": "local_json_fallback",
                "fallback_active": True,
                "database": "local_json",
                "tls_srv": False,
                "error": self.last_error,
            }

        return {
            "connected": False,
            "mode": "unavailable",
            "fallback_active": False,
            "database": db_name,
            "tls_srv": is_srv,
            "error": self.last_error,
        }


mongo_store = BaggageMongoStore()

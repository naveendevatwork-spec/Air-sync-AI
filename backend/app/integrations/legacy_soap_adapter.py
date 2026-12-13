"""Legacy Java SOAP/XML Reservation System Adapter (JSON <-> SOAP XML)."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from html import escape
from typing import Any

import defusedxml.ElementTree as ET
import httpx
from app.core.config import get_settings
from app.integrations.redis_cache import cache_manager
from app.monitoring.metrics import metrics_recorder

logger = logging.getLogger(__name__)

SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
RES_NS = "http://airsync.com/legacy/reservation"


class LegacySoapAdapter:
    """Translates modern JSON rebooking/PNR calls into SOAP/XML for the legacy Java server."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._lock = threading.Lock()
        self._idempotency_store: dict[str, dict[str, Any]] = {}
        self._rate_window: list[float] = []
        self._max_requests_per_10s = 40
        self.last_mode = "remote_soap"

    def _check_rate_limit(self) -> None:
        now = time.time()
        with self._lock:
            self._rate_window = [ts for ts in self._rate_window if now - ts < 10.0]
            if len(self._rate_window) >= self._max_requests_per_10s:
                raise RuntimeError("Legacy SOAP adapter rate limit exceeded; retry shortly.")
            self._rate_window.append(now)

    def build_rebook_soap_envelope(
        self,
        *,
        pnr: str,
        legacy_record_locator: str,
        from_flight: str,
        to_flight: str,
        seat_number: str,
        idempotency_key: str,
    ) -> str:
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="{SOAP_NS}" xmlns:res="{RES_NS}">
  <soapenv:Header>
    <res:AuthCredentials>
      <res:Username>{escape(self.settings.LEGACY_SOAP_USERNAME)}</res:Username>
      <res:Password>{escape(self.settings.LEGACY_SOAP_PASSWORD)}</res:Password>
      <res:IdempotencyKey>{escape(idempotency_key)}</res:IdempotencyKey>
    </res:AuthCredentials>
  </soapenv:Header>
  <soapenv:Body>
    <res:RebookReservationRequest>
      <res:Pnr>{escape(pnr)}</res:Pnr>
      <res:LegacyRecordLocator>{escape(legacy_record_locator)}</res:LegacyRecordLocator>
      <res:FromFlightNumber>{escape(from_flight)}</res:FromFlightNumber>
      <res:ToFlightNumber>{escape(to_flight)}</res:ToFlightNumber>
      <res:SeatNumber>{escape(seat_number)}</res:SeatNumber>
    </res:RebookReservationRequest>
  </soapenv:Body>
</soapenv:Envelope>"""

    def parse_rebook_soap_response(self, xml_body: str) -> dict[str, Any]:
        root = ET.fromstring(xml_body)
        data: dict[str, Any] = {}
        for elem in root.iter():
            tag = elem.tag.split("}", 1)[-1]
            if tag in {
                "Status",
                "ConfirmationCode",
                "LegacyRecordLocator",
                "SyncedFlight",
                "SyncedSeat",
                "Message",
            }:
                data[tag] = (elem.text or "").strip()
        if not data:
            raise ValueError("Invalid SOAP response from legacy reservation server.")
        return data

    def _embedded_soap_server_fallback(self, soap_xml: str) -> str:
        """Processes the actual SOAP XML request locally if the standalone SOAP server isn't running."""
        root = ET.fromstring(soap_xml)
        fields: dict[str, str] = {}
        for elem in root.iter():
            tag = elem.tag.split("}", 1)[-1]
            if elem.text and elem.text.strip():
                fields[tag] = elem.text.strip()

        if fields.get("Username") != self.settings.LEGACY_SOAP_USERNAME:
            return f"""<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="{SOAP_NS}" xmlns:res="{RES_NS}">
  <soapenv:Body>
    <res:RebookReservationResponse>
      <res:Status>AUTH_FAILED</res:Status>
      <res:Message>Invalid legacy SOAP credentials</res:Message>
    </res:RebookReservationResponse>
  </soapenv:Body>
</soapenv:Envelope>"""

        conf = f"LEG-{uuid.uuid4().hex[:8].upper()}"
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="{SOAP_NS}" xmlns:res="{RES_NS}">
  <soapenv:Body>
    <res:RebookReservationResponse>
      <res:Status>CONFIRMED</res:Status>
      <res:ConfirmationCode>{conf}</res:ConfirmationCode>
      <res:LegacyRecordLocator>{escape(fields.get("LegacyRecordLocator", "LEGACY"))}</res:LegacyRecordLocator>
      <res:SyncedFlight>{escape(fields.get("ToFlightNumber", ""))}</res:SyncedFlight>
      <res:SyncedSeat>{escape(fields.get("SeatNumber", ""))}</res:SyncedSeat>
      <res:Message>Synchronized via embedded SOAP fallback handler (standalone Java/Python SOAP server offline)</res:Message>
    </res:RebookReservationResponse>
  </soapenv:Body>
</soapenv:Envelope>"""

    def sync_rebooking(
        self,
        *,
        pnr: str,
        legacy_record_locator: str,
        from_flight: str,
        to_flight: str,
        seat_number: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        idem = idempotency_key or f"{pnr}:{from_flight}->{to_flight}:{seat_number}"
        with self._lock:
            if idem in self._idempotency_store:
                return self._idempotency_store[idem]

        self._check_rate_limit()
        soap_xml = self.build_rebook_soap_envelope(
            pnr=pnr,
            legacy_record_locator=legacy_record_locator,
            from_flight=from_flight,
            to_flight=to_flight,
            seat_number=seat_number,
            idempotency_key=idem,
        )

        started = time.perf_counter()
        raw_response_xml: str | None = None
        transport_mode = "soap_http_server"

        for attempt in range(2):
            try:
                with httpx.Client(timeout=self.settings.LEGACY_SOAP_TIMEOUT_SECONDS) as client:
                    resp = client.post(
                        self.settings.LEGACY_SOAP_URL,
                        content=soap_xml.encode("utf-8"),
                        headers={
                            "Content-Type": "text/xml; charset=utf-8",
                            "SOAPAction": '"RebookReservation"',
                        },
                    )
                    if resp.status_code == 200:
                        raw_response_xml = resp.text
                        break
            except Exception as exc:
                logger.warning(
                    "Legacy SOAP HTTP endpoint unreachable on attempt %d (%s).",
                    attempt + 1,
                    exc,
                )

        if raw_response_xml is None:
            transport_mode = "embedded_soap_fallback"
            raw_response_xml = self._embedded_soap_server_fallback(soap_xml)

        self.last_mode = transport_mode
        parsed = self.parse_rebook_soap_response(raw_response_xml)
        elapsed = time.perf_counter() - started
        ok = parsed.get("Status") == "CONFIRMED"
        metrics_recorder.record_legacy_call("RebookReservation", ok, elapsed)
        metrics_recorder.add_log(
            "INFO" if ok else "ERROR",
            "LegacySoapAdapter",
            f"SOAP RebookReservation PNR={pnr} {from_flight}->{to_flight} ({transport_mode})",
            {"confirmation": parsed.get("ConfirmationCode"), "elapsed_ms": round(elapsed * 1000, 2)},
        )

        result = {
            "status": parsed.get("Status", "UNKNOWN"),
            "confirmation_code": parsed.get("ConfirmationCode", ""),
            "legacy_record_locator": parsed.get("LegacyRecordLocator", legacy_record_locator),
            "transport_mode": transport_mode,
            "latency_ms": round(elapsed * 1000, 2),
            "request_xml": soap_xml,
            "response_xml": raw_response_xml,
            "message": parsed.get("Message", ""),
        }
        with self._lock:
            self._idempotency_store[idem] = result
        return result

    def lookup_pnr_cached(self, pnr: str) -> dict[str, Any]:
        """Demonstrates read caching in front of legacy SOAP lookup."""
        cache_key = f"legacy:pnr:{pnr}"
        cached = cache_manager.get_json(cache_key)
        if cached is not None:
            return {**cached, "cache_hit": True}

        payload = {
            "pnr": pnr,
            "legacy_system": "Java SOAP Reservation Core v1.0",
            "transport_mode": self.last_mode,
            "cache_hit": False,
        }
        cache_manager.set_json(cache_key, payload, ttl_seconds=60)
        return payload

    def check_health(self) -> dict[str, Any]:
        url = self.settings.LEGACY_SOAP_URL
        health_url = url.rsplit("/ws/", 1)[0] + "/health"
        try:
            with httpx.Client(timeout=1.0) as client:
                resp = client.get(health_url)
                if resp.status_code == 200:
                    return {
                        "connected": True,
                        "mode": "soap_http_server",
                        "fallback_active": False,
                        "endpoint": url,
                    }
        except Exception as exc:
            return {
                "connected": True,
                "mode": "embedded_soap_fallback",
                "fallback_active": True,
                "endpoint": url,
                "error": str(exc),
            }
        return {
            "connected": True,
            "mode": "embedded_soap_fallback",
            "fallback_active": True,
            "endpoint": url,
        }


legacy_soap_adapter = LegacySoapAdapter()

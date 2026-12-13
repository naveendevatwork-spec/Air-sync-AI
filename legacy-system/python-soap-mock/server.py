"""Standalone SOAP/XML Legacy Airline Reservation Server (runs on port 8090)."""

from __future__ import annotations

import json
import sqlite3
import uuid
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from xml.sax.saxutils import escape

DB_PATH = Path(__file__).resolve().parent / "legacy_reservations.db"
EXPECTED_USER = "airsync_adapter"
EXPECTED_PASS = "legacy-demo-secret"

SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
RES_NS = "http://airsync.com/legacy/reservation"


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS legacy_rebookings (
            id TEXT PRIMARY KEY,
            pnr TEXT NOT NULL,
            locator TEXT NOT NULL,
            from_flight TEXT NOT NULL,
            to_flight TEXT NOT NULL,
            seat_number TEXT NOT NULL,
            confirmation_code TEXT NOT NULL,
            idempotency_key TEXT UNIQUE NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


class LegacySoapHandler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: str, content_type: str) -> None:
        encoded = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, json.dumps({"status": "UP", "service": "legacy-soap-server"}), "application/json")
            return
        if self.path == "/ws/reservations.wsdl":
            wsdl = f"""<?xml version="1.0" encoding="UTF-8"?>
<definitions xmlns="http://schemas.xmlsoap.org/wsdl/" targetNamespace="{RES_NS}">
  <service name="LegacyReservationService">
    <documentation>Simulated On-Premise Java SOAP Reservation System</documentation>
  </service>
</definitions>"""
            self._send(200, wsdl, "text/xml; charset=utf-8")
            return
        self._send(404, "Not Found", "text/plain")

    def do_POST(self) -> None:
        if self.path != "/ws/reservations":
            self._send(404, "Not Found", "text/plain")
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw_xml = self.rfile.read(length).decode("utf-8")
        root = ET.fromstring(raw_xml)
        fields: dict[str, str] = {}
        for elem in root.iter():
            tag = elem.tag.split("}", 1)[-1]
            if elem.text and elem.text.strip():
                fields[tag] = elem.text.strip()

        if fields.get("Username") != EXPECTED_USER or fields.get("Password") != EXPECTED_PASS:
            fault = f"""<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="{SOAP_NS}" xmlns:res="{RES_NS}">
  <soapenv:Body>
    <res:RebookReservationResponse>
      <res:Status>AUTH_FAILED</res:Status>
      <res:Message>Invalid SOAP AuthCredentials</res:Message>
    </res:RebookReservationResponse>
  </soapenv:Body>
</soapenv:Envelope>"""
            self._send(200, fault, "text/xml; charset=utf-8")
            return

        idem = fields.get("IdempotencyKey", str(uuid.uuid4()))
        pnr = fields.get("Pnr", "")
        locator = fields.get("LegacyRecordLocator", "")
        from_flight = fields.get("FromFlightNumber", "")
        to_flight = fields.get("ToFlightNumber", "")
        seat = fields.get("SeatNumber", "")

        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT confirmation_code FROM legacy_rebookings WHERE idempotency_key = ?", (idem,)
        ).fetchone()
        if row:
            conf = row[0]
        else:
            conf = f"SOAP-{uuid.uuid4().hex[:8].upper()}"
            conn.execute(
                """
                INSERT INTO legacy_rebookings
                (id, pnr, locator, from_flight, to_flight, seat_number, confirmation_code, idempotency_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), pnr, locator, from_flight, to_flight, seat, conf, idem),
            )
            conn.commit()
        conn.close()

        resp_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="{SOAP_NS}" xmlns:res="{RES_NS}">
  <soapenv:Body>
    <res:RebookReservationResponse>
      <res:Status>CONFIRMED</res:Status>
      <res:ConfirmationCode>{conf}</res:ConfirmationCode>
      <res:LegacyRecordLocator>{escape(locator)}</res:LegacyRecordLocator>
      <res:SyncedFlight>{escape(to_flight)}</res:SyncedFlight>
      <res:SyncedSeat>{escape(seat)}</res:SyncedSeat>
      <res:Message>Committed to legacy reservation database</res:Message>
    </res:RebookReservationResponse>
  </soapenv:Body>
</soapenv:Envelope>"""
        self._send(200, resp_xml, "text/xml; charset=utf-8")

    def log_message(self, format: str, *args) -> None:
        return


def main() -> None:
    init_db()
    server = HTTPServer(("0.0.0.0", 8090), LegacySoapHandler)
    print("Legacy SOAP Mock Server listening on http://0.0.0.0:8090/ws/reservations")
    server.serve_forever()


if __name__ == "__main__":
    main()

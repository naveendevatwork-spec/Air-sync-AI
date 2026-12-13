# Legacy Reservation System Integration

## Integration Flow

```mermaid
sequenceDiagram
  participant P as Passenger / AI Agent
  participant B as FastAPI Rebooking Service
  participant A as LegacySoapAdapter
  participant S as Legacy SOAP Reservation Server
  participant D as Legacy DB

  P->>B: Confirm Rebooking (PNR AIR204 -> AI509, Seat 10A)
  B->>A: sync_rebooking(pnr, locator, from, to, seat)
  A->>A: Check idempotency key & sliding-window rate limit
  A->>S: HTTP POST /ws/reservations (SOAP 1.1 XML + AuthCredentials)
  S->>S: Validate Username/Password & IdempotencyKey
  S->>D: Persist legacy_rebookings row
  D-->>S: Confirmation Code (SOAP-XXXX / JAVA-XXXX)
  S-->>A: SOAP XML RebookReservationResponse
  A-->>B: Parsed JSON Confirmation + Latency Metric
  B-->>P: Commit PNR, issue Boarding Pass, emit booking-events
```

## Implemented Adapter Safeguards (`backend/app/integrations/legacy_soap_adapter.py`)
1. **JSON ↔ SOAP/XML Translation:** Generates valid SOAP 1.1 `<soapenv:Envelope>` requests and parses `<RebookReservationResponse>` XML.
2. **Authentication:** Injects `LEGACY_SOAP_USERNAME` and `LEGACY_SOAP_PASSWORD` inside `<res:AuthCredentials>`.
3. **Timeouts & Retries:** Enforces `LEGACY_SOAP_TIMEOUT_SECONDS` (default 5s) with safe retry on transport error.
4. **Idempotency:** Caches confirmation codes by `pnr:from->to:seat` key on both adapter and mock server so retries never double-book.
5. **Rate Limiting & Read Caching:** Protects legacy core with a sliding window limiter (`40 req/10s`) and Redis-cached read lookups (`lookup_pnr_cached`).
6. **Artifacts:** Includes both a runnable Python SOAP/XML mock server (`legacy-system/python-soap-mock/server.py`) and a Spring Boot Java 17 implementation (`legacy-system/java-soap-server/`).

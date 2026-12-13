# End-to-End Demo Guide & Presentation Outline

## Reproducible Demo Scenario: `AI204` (`TRV -> DEL`) 180-Min Delay → `AI509`

1. **Open two browser tabs** at `http://localhost:5173`.
2. **Tab 1 (Passenger):** Open the **Register** tab, create a new **Passenger** account, then on the Passenger Dashboard book flight `AI204` (`TRV -> DEL`, optional connection `AI405` `DEL -> DXB`) with checked baggage enabled.
3. **Tab 2 (Operations Staff):** Open the **Register** tab, create a new **Airline Operations Staff** account.
4. **Trigger Delay:** On **Ops Overview**, click **Trigger AI204 180-Min Delay Demo** (or go to **Flight Management** and delay `AI204` by 180 minutes).
5. **Event & Real-Time Alert:** Observe `flight-events` and `passenger-notifications` in Ops Overview; switch to **Tab 1** — without refreshing, the Passenger Dashboard shows the real-time WebSocket disruption banner, `+180 min` delay, and **HIGH** connection risk on `AI405`.
6. **AI Recovery Assistant:** Open **AI Recovery Agent** in Tab 1 and click the suggestion: *"My flight has been delayed by three hours. Find the earliest alternative and rebook me if there is a seat available."*
7. **Inspect Tool Traces & Approve:** Expand **Inspect LangGraph nodes & backend tool traces** to show real tool calls (`get_passenger_booking`, `get_flight_status`, `search_alternative_flights`, `get_available_seats`, `calculate_connection_risk`, `check_voucher_eligibility`, `get_baggage_status`). Click **Approve & Execute**.
8. **Verify Rebooking & Boarding Pass:** Confirm PNR `AIR204` is now on `AI509` with a Legacy SOAP confirmation code (`SOAP-...` or `LEG-...`), and open **Boarding Pass** to show the updated QR pass.
9. **Voucher Claim & Redemption:** In Tab 1 **Voucher Wallet**, claim the eligible **MEAL** / **HOTEL** voucher. In Tab 2 **Voucher Operations**, click **Validate & Redeem** (and verify duplicate redemption is blocked).
10. **Baggage Transfer:** In Tab 2 **Baggage Operations**, record a `TRANSFER` scan for `AI0987654321` onto `AI509`. In Tab 1 **Baggage Tracker**, view the updated 6-stage timeline.
11. **Observability:** Open **System Monitoring** in Tab 2 (and `http://localhost:8000/metrics`) to inspect real API latency, Redis cache hit rate, Kafka events consumed, agent tool calls, and Legacy SOAP XML envelopes.

---

## Hackathon PPT Slide Outline
1. **Title:** Air sync AI — Intelligent Airline Disruption Recovery Platform
2. **Problem:** Airport desk queues, delayed rebooking, lost baggage visibility, legacy GDS strain
3. **Solution Overview:** Dual-portal Passenger App + Airline Operations Control backed by unified APIs
4. **System Architecture:** React/TS + FastAPI + LangGraph + PostgreSQL + MongoDB + Redis + Kafka
5. **Agentic AI Workflow:** LangGraph 12-tool state graph, OpenRouter Nemotron / Gemini switchability, confirmation gates
6. **Legacy SOAP/XML Integration:** JSON ↔ SOAP Adapter, idempotency, rate limiting, Python & Java servers
7. **Event-Driven Real-Time Recovery:** Kafka topics, background workers, WebSocket push alerts
8. **Security & Observability:** JWT + RBAC, PNR isolation, Ruff/Bandit CI, Prometheus + Grafana
9. **Live Demo Flow:** AI204 (TRV→DEL) 180m Delay → AI509 Rebooking + Vouchers + Baggage Transfer
10. **Production Scaling Roadmap:** Multi-region HA, Debezium WAL CDC, Kubernetes HPA, Failover

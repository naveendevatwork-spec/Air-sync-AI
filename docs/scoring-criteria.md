# Hackathon Evaluation Criteria Mapping (100 Marks)

| # | Criterion | Implemented Artifacts & Verification |
|---|---|---|
| 1 | **Problem Solving & Functional Completeness** | Full Passenger Portal (Dashboard, Status, Rebooking, Boarding Pass QR, Voucher Wallet QR, Baggage Timeline, History, AI Chat) + Airline Operations Dashboard |
| 2 | **Agentic AI (LangGraph + Switchable LLM)** | `backend/app/agent/` — Stateful LangGraph `StateGraph` with 12 live backend tools, OpenRouter (`nvidia/nemotron-3.5-lightning:free`), Google (`gemini-3.5-flash-lite`), explicit confirmation before mutations, and transparent Demo-Agent fallback |
| 3 | **Relational Database Engineering** | `backend/app/models/entities.py` + `alembic/` — Normalized schema (11 tables), FKs, indexes, unique seat constraints, transactional rebooking with `FOR UPDATE` |
| 4 | **NoSQL & Polyglot Persistence** | `backend/app/integrations/mongodb_store.py` — Append-only baggage scan events (`CHECKED_IN` → `ARRIVED` / `EXCEPTION`) in MongoDB with indexed tag/PNR queries |
| 5 | **Caching Strategy** | `backend/app/integrations/redis_cache.py` — TTL-based caching for flights, airports, and ops summaries with explicit invalidation on mutation and hit/miss counters; never authoritative for final seat booking |
| 6 | **Event-Driven Streaming & Real-Time** | `backend/app/integrations/kafka_bus.py` + `workers/event_worker.py` + `websocket_hub.py` — 5 Kafka topics, idempotent consumers, WebSocket live updates to React UI |
| 7 | **Legacy System Integration** | `legacy_soap_adapter.py` + `legacy-system/` — Real JSON ↔ SOAP/XML translation, credentials, retries, idempotency, rate limiting, Python & Java Spring Boot servers |
| 8 | **Security & Code Quality** | JWT auth, bcrypt hashing, RBAC (`passenger` vs `staff`), PNR ownership checks, rate-limiting middleware, AuditLog, Ruff, Bandit, GitHub Actions CI, Dependabot |
| 9 | **Observability & Monitoring** | `backend/app/monitoring/metrics.py` + `infrastructure/prometheus/` + `grafana/` — Real Prometheus `/metrics`, alert rules, live Ops Monitoring dashboard |
| 10 | **UI/UX & Deployment Readiness** | Responsive Navy/White/Sky-Blue Airline UI (`frontend/`), Docker Compose full stack (`infrastructure/docker-compose.yml`), reproducible AI204→AI509 demo & automated E2E tests |

# Architecture — Air sync AI

## 1. Implemented Local & Docker Architecture

```mermaid
flowchart LR
  UI["React + Vite + TS<br/>(Passenger & Ops Portals)"]
  API["FastAPI BFF<br/>REST + JWT + WebSocket Hub"]
  LG["LangGraph AI Agent<br/>(OpenRouter Nemotron / Gemini / Demo Fallback)"]
  PG["Supabase / PostgreSQL<br/>(PNR, Flights, Seats, Vouchers, Audit)"]
  MG["MongoDB Atlas (Cloud)<br/>(Shared Baggage Scan Timelines)"]
  RD["Redis / TTL Fallback<br/>(Flight & Ops Cache)"]
  KF["Apache Kafka / Async Bus<br/>(5 Topics + Background Workers)"]
  SOAP["Legacy SOAP Adapter<br/>(JSON <-> SOAP/XML)"]
  LEG["Java Spring Boot / Python SOAP Mock<br/>(Legacy Reservation DB)"]
  OBS["Prometheus + Grafana<br/>(/metrics + Alert Rules)"]

  UI <-->|REST + WS| API
  API --> LG
  LG --> API
  API --> PG
  API --> MG
  API --> RD
  API --> KF
  KF -->|Alerts & Cache Invalidation| API
  API --> SOAP --> LEG
  API --> OBS
```

### Key Architectural Guarantees
- **Authoritative Seat Locking:** Redis caches read snapshots of flight lists/counts, while final seat reservation runs inside a database transaction (`SELECT ... FOR UPDATE` on PostgreSQL + unique `(flight_id, seat_number)` constraints).
- **Polyglot Persistence:** Relational integrity (users, flights, seats, PNRs, boarding passes, vouchers, audit logs) lives in Supabase PostgreSQL; shared cross-device baggage scan events live in **MongoDB Atlas** accessed exclusively via FastAPI (`MONGODB_URI`). Local JSON fallback is disabled by default (`ALLOW_LOCAL_BAGGAGE_FALLBACK=false`) and never allowed in production.
- **Event-Driven Change Propagation & CDC Roadmap:** Domain mutations publish idempotent envelopes to `flight-events`, `booking-events`, `voucher-events`, `baggage-events`, and `passenger-notifications`. In production, **Debezium PostgreSQL Connector** can stream WAL changes directly into Kafka topics to complement application-level events. (Full WAL CDC is documented as production roadmap and not claimed as active in local dev.)

---

## 2. Proposed Production Cloud Architecture (Scaling & HA)

| Layer | Local / Hackathon Implementation | Production Target Architecture |
|---|---|---|
| Ingress & Edge | Vite dev / direct FastAPI `:8000` | Cloud Load Balancer + WAF + TLS termination |
| Backend Compute | Single `uvicorn` process | Horizontally autoscaled FastAPI pods behind Kubernetes HPA |
| AI Orchestration | LangGraph in-process thread state | Distributed LangGraph checkpointer (PostgreSQL/Redis) + rate-limited LLM gateway |
| Relational DB | Supabase PostgreSQL / Local PG16 | Primary-Replica PostgreSQL with read replicas & automated failover |
| Baggage NoSQL | MongoDB Atlas (`mongodb+srv://`) | Sharded MongoDB Atlas cluster indexed by `baggage_tag` & timestamp |
| Cache | Single Redis / memory fallback | Redis Cluster (Sentinel HA) |
| Event Streaming | Single Kafka / async queue fallback | Multi-broker Apache Kafka + Debezium CDC + dedicated consumer worker autoscaling |
| Legacy Integration | SOAP HTTP Mock Server (`:8090`) | mTLS VPN tunnel to on-premise IBM/Java GDS SOAP Core with circuit breaker |
| Observability | Prometheus + Grafana (`/metrics`) | Managed Prometheus + Grafana + PagerDuty alert routing |

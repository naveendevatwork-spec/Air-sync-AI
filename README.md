# Air sync AI — Intelligent Airline Disruption Recovery Platform

**Air sync AI** is a cloud-ready airline disruption recovery platform combining a **React + TypeScript** passenger & operations control center, a **FastAPI** backend-for-frontend (BFF), a **LangGraph** tool-calling AI recovery agent, **Supabase / PostgreSQL** transactional bookings, **MongoDB Atlas** cloud-shared baggage scan timelines, **Redis/TTL cache** flight snapshots, **Apache Kafka/async event bus** streaming workers, **WebSocket** real-time sync, **Prometheus/Grafana** telemetry, and a **SOAP/XML** legacy reservation system adapter.

---

## 1. Quick Start & Cloud Database Setup (Supabase + MongoDB Atlas)

### Step 1 — Configure `.env`
```bash
cp .env.example .env
```

### Step 2 — Configure Supabase PostgreSQL (Primary Relational Store)
1. In your Supabase project, open **Connect → Session Pooler** (IPv4 port `5432`).
2. Set `DATABASE_URL` in `.env`:
   ```env
   DATABASE_URL=postgresql+psycopg2://postgres.<PROJECT_REF>:<DB_PASSWORD>@aws-0-<REGION>.pooler.supabase.com:5432/postgres?sslmode=require
   ```
3. Apply migrations:
   ```bash
   cd backend
   alembic upgrade head
   ```

### Step 3 — Configure MongoDB Atlas (Cloud Shared Baggage Store)
All web and mobile clients retrieve and record baggage scan events strictly through the FastAPI backend, which connects to **MongoDB Atlas** using `MONGODB_URI` (never exposed to frontend code):
1. Create a free **M0** cluster at https://www.mongodb.com/atlas.
2. Under **Database Access**, create a database user with read/write permissions on `airsync_baggage`.
3. Under **Network Access**, allowlist your backend host IP (or `0.0.0.0/0` for cloud/hackathon demos).
4. Under **Connect → Drivers (Python)**, copy the SRV connection string and set it in `.env`:
   ```env
   MONGODB_URI=mongodb+srv://<username>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority&appName=AirSyncAI
   MONGODB_DATABASE=airsync_baggage
   ALLOW_LOCAL_BAGGAGE_FALLBACK=false
   ```
5. Verify connection health via `GET /api/v1/monitoring/health` (`databases.mongodb.mode` = `mongodb_atlas`, `connected` = `true`).
6. *(Offline Dev Only)* To run without Atlas in non-production offline mode, explicitly set `ALLOW_LOCAL_BAGGAGE_FALLBACK=true` in `.env`. Local JSON is never used when `ALLOW_LOCAL_BAGGAGE_FALLBACK=false` or `APP_ENV=production`.

### Step 4 — Configure OAG External Flight Data (Optional Live Schedules, Connections & Master Data)
Air sync AI preserves synthetic flights in Supabase (`AI204`, `AI509`) for reliable demo disruptions while enriching alternative flight searches and airport/carrier reference data with real **OAG APIs** (`https://api.oag.com` using the `Subscription-Key` header):
1. Activate **Flight Info**, **Connections**, and **Master Data** on the [OAG Developer Portal](https://developers.oag.com/).
2. Paste your Primary (and optional Secondary fallback) subscription keys into your local `.env`:
   ```env
   OAG_ENABLED=true
   OAG_BASE_URL=https://api.oag.com
   OAG_FLIGHT_INFO_API_KEY=your_oag_flight_info_primary_key
   OAG_CONNECTIONS_API_KEY=your_oag_connections_primary_key
   OAG_MASTER_DATA_API_KEY=your_oag_master_data_primary_key
   ```
3. All OAG responses are cached (`OAG_CACHE_TTL_SECONDS=300`) and rate-limited (`OAG_MAX_CALLS_PER_MINUTE=20`) on the FastAPI backend to protect free-tier quotas. Real OAG options are labeled `OAG Live Flight Info` / `OAG Live Connections` alongside `Synthetic Demo` flights.

### Step 5 — Optional Legacy SOAP Mock Server (Port 8090)
```bash
python legacy-system/python-soap-mock/server.py
```

### Step 5 — Start FastAPI Backend (Port 8000)
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
- Swagger / OpenAPI Docs: http://localhost:8000/docs
- Prometheus Metrics: http://localhost:8000/metrics
- System Health: http://localhost:8000/api/v1/monitoring/health

### Step 6 — Start React Frontend (Port 5173)
```bash
cd frontend
npm install
npm run dev
```
- Web App: http://localhost:5173

---

## 2. Full Stack via Docker Compose

```bash
cd infrastructure
docker compose up --build
```
Services started:
- Frontend (`http://localhost:5173`)
- FastAPI Backend (`http://localhost:8000`)
- Legacy SOAP Mock Server (`http://localhost:8090`)
- PostgreSQL (`5432`), MongoDB (`27017`), Redis (`6379`), Apache Kafka (`9092`)
- Prometheus (`http://localhost:9090`) & Grafana (`http://localhost:3001`)

---

## 3. LLM & API Key Configuration

Air sync AI uses a centralized provider abstraction (`backend/app/agent/llm_config.py` and `providers.py`) so models can be switched via `.env` without modifying agent logic.

### Primary Model — NVIDIA Nemotron 3.5 Lightning Free (OpenRouter)
1. Visit https://openrouter.ai/
2. Create an account.
3. Open the **API Keys** section.
4. Generate an API key.
5. Set `OPENROUTER_API_KEY` in `.env`.
6. Configure:
   ```env
   LLM_PROVIDER=openrouter
   LLM_MODEL=nvidia/nemotron-3.5-lightning:free
   OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
   ```
7. Test connectivity via `GET /api/v1/agent/status`.

Reference: https://openrouter.ai/nvidia/nemotron-3.5-lightning:free

### Alternative Model — Gemini 3.5 Flash-Lite (Google Gemini API)
1. Visit https://aistudio.google.com/
2. Create or select a Google AI project.
3. Generate a Gemini API key.
4. Set `GEMINI_API_KEY` in `.env`.
5. Configure:
   ```env
   LLM_PROVIDER=google
   LLM_MODEL=gemini-3.5-flash-lite
   ```
6. Test connectivity via `GET /api/v1/agent/status`.

Reference: https://ai.google.dev/gemini-api/docs

> **Demo-Agent Fallback Mode:** If no valid API key is set or a free endpoint times out, booking/status/voucher/baggage services continue working normally, and the AI agent switches to a clearly labeled **Demo-Agent Mode** driven by deterministic backend tool outputs. It never pretends a fallback response came from an LLM.

---

## 4. Multi-Airline Architecture & Accounts (No Email Verification Required)

Air sync AI operates as a **multi-airline tenant platform** pre-seeded with three participating airlines (**Air India `AI`**, **IndiGo `6E`**, **Emirates `EK`**), 5 airports (`TRV`, `DEL`, `BLR`, `BOM`, `DXB`), and 11 bookable demo flights:
1. **Passenger Portal (`role = "passenger"`):** Separate passenger registration (not tied to a single airline). Search and book across airlines, complete online check-in, access boarding passes, track baggage in MongoDB Atlas, compare curated recovery offers (`FASTEST`, `BALANCED`, `FLEXIBLE`), receive real-time notifications, manage multiple trips, and use the LangGraph AI Recovery Agent.
2. **Airline Operations Staff (`role = "staff"`):** Select your airline during registration (`AI`, `6E`, or `EK`) to receive an airline-scoped workspace (`airline_id` enforced on every API route and reinforced by [`docs/supabase-rls.sql`](docs/supabase-rls.sql)). Staff can never inspect or modify another airline's flights, bookings, baggage, vouchers, disruptions, or settings.

All registered users, flights, recovery offers, notifications, and bookings are stored in **Supabase PostgreSQL** (`alembic upgrade head`).

---

## 5. Quality, Security & Testing

```bash
# Lint
ruff check backend tests

# Security static scan
bandit -r backend/app -c pyproject.toml

# End-to-end automated tests
pytest -v tests

# Frontend type-check & production build
cd frontend && npm run build
```

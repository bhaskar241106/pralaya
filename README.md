# PRALAYA-X

**Voice-First Agentic Swarm for Multi-Hazard Disaster Intelligence and Emergency Decision Support**

> **Operational Boundary Notice:** PRALAYA-X complements existing government disaster management authorities, warning systems, and emergency response services in Andhra Pradesh. It does **not** replace official authorities or statutory decision-making. All consequential actions require explicit human approval.

---

## Milestone 1 Status (Foundation Phase)

This repository establishes the modular engineering foundation for PRALAYA-X:
- **Backend:** FastAPI, Pydantic v2 contracts, SQLAlchemy 2.0 (async) + Alembic, PostgreSQL/PostGIS-ready schema (with zero-dependency SQLite default for local dev/CI), WebSocket live updates.
- **Agentic Swarm:** LangGraph `StateGraph` Central Orchestrator coordinating typed specialist agents (`WaterResourcesAgent`, `MunicipalAdministrationAgent`, `TransportAndRoadsAgent`, `HomeAndPublicSafetyAgent`, and `RevenueCoordinationAgent`) behind restricted read-only tool boundaries.
- **Voice Pipeline:** Provider-independent interfaces for Noise Reduction, VAD (Silero-ready), STT (Sarvam Saaras / local Whisper-ready), and TTS (Sarvam Bulbul-ready), supporting Telugu (`te-IN`), English (`en-IN`), and Telugu-English mixed speech.
- **Geospatial:** Shapely + GeoPandas GeoJSON export and Leaflet operational map visualization.
- **Security:** JWT authentication, bcrypt password hashing, RBAC + department boundaries, prompt-injection sanitization, phone-number redaction, sliding-window rate limiting, and immutable audit logging.
- **Mock Scope:** Milestone 1 uses mock AI, mock voice providers, and simulated reference infrastructure. No live Sarvam, Ollama, or government departmental feeds are connected by default.

---

## Repository Structure

```text
PRALAYA-X/
├── backend/
│   ├── alembic/                 # Database migrations
│   ├── app/
│   │   ├── api/                 # FastAPI v1 REST + WebSocket routes
│   │   ├── agents/              # LangGraph orchestrator + 5 specialist layers
│   │   ├── config/              # Pydantic BaseSettings environment config
│   │   ├── core/                # Structured logging (structlog) + exceptions
│   │   ├── database/            # Async SQLAlchemy engine/session management
│   │   ├── geospatial/          # Shapely / GeoPandas / GeoJSON utilities
│   │   ├── models/              # SQLAlchemy ORM tables
│   │   ├── schemas/             # Foundation Pydantic v2 data contracts
│   │   ├── security/            # JWT, bcrypt, RBAC, rate limiting, sanitization
│   │   ├── services/            # AI provider abstraction, incident & audit services
│   │   ├── voice/               # Provider-independent audio/VAD/STT/TTS pipeline
│   │   ├── workflows/           # End-to-end orchestration + approval coordinator
│   │   └── main.py              # FastAPI application entrypoint
│   ├── tests/                   # Unit & integration pytest suite
│   ├── alembic.ini
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── .env.example
├── frontend/                    # React + TypeScript + Vite + Leaflet console
├── infrastructure/database/     # PostgreSQL + PostGIS initialization SQL
├── shared/                      # Exported JSON contracts & terminology
├── docs/                        # Architecture, security, agent, voice, roadmap docs
├── scripts/                     # Developer utility scripts (schema export)
└── .github/                     # CI workflow, issue templates, PR template
```

---

## Quick Start

### 1. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API docs will be available at `http://127.0.0.1:8000/docs`, and health check at `http://127.0.0.1:8000/api/v1/health`.

### 2. Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Demo login credentials for local Milestone 1 testing:
- **Collector (Full approval rights):** `collector.ntr` / `PralayaDev!2026`
- **Water Officer:** `water.officer` / `PralayaWater!2026`
- **Field Operator:** `field.operator` / `PralayaField!2026`
- **Auditor:** `auditor.state` / `PralayaAudit!2026`

*(Demo users can be disabled via `ENABLE_DEMO_USERS=false`.)*

### 3. Database Setup (PostgreSQL + PostGIS)

For local development and automated tests, `DATABASE_URL=sqlite+aiosqlite:///./pralaya_dev.db` works out of the box.

For PostgreSQL 15+ with PostGIS:
1. Create database and run `infrastructure/database/init_postgis.sql`.
2. Set `DATABASE_URL`, `DATABASE_SYNC_URL`, and `ENABLE_POSTGIS=true` in `backend/.env`.
3. Run Alembic migrations:
   ```powershell
   cd backend
   alembic upgrade head
   ```

### 4. Native Android App & Wireless Debugging

PRALAYA-X packages the React/TypeScript console into a **web-native Android application** (`org.pralayax.ops`) using Capacitor (`frontend/android/`):

```powershell
# 1. Start the backend bound to LAN (0.0.0.0:8010)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8010

# 2. Pair/connect your Android phone over Wireless Debugging (Developer Options -> Wireless Debugging)
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" pair <PHONE_IP>:<PAIR_PORT>
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" connect <PHONE_IP>:<DEBUG_PORT>

# 3. Build & install the native APK directly onto your phone
.\scripts\deploy_android.ps1
```

On the Android app's sign-in screen, enter your PC's Wi-Fi URL (e.g. `http://<YOUR_PC_LAN_IP>:8010`) in **Backend Server URL**.

### Hands-Free Voice Operation

Start everything with no click needed:

```powershell
.\scripts\start_voice_kiosk.ps1
```

This opens the app in its own Chrome profile with the microphone and sound allowed for the
PRALAYA-X address only. In an ordinary browser, allow the microphone once.

Web, mobile, and desktop all use `POST /api/v1/voice/assistant`, so the same words work everywhere:

| Say | What happens |
| --- | --- |
| "Canal water is rising near Benz Circle" | Records and analyses the report |
| "What is pending" / "latest incident" / "list incidents" | Reads them aloud |
| "Approve" or "reject", then "confirm" | Decides one action (HQ only) |
| "Skip" / "cancel" / "repeat" | Next action / change nothing / say it again |
| "Open map" / "show routes" / "show agents" | Moves around the screen |
| "Nearest hospital" / "weather" | Live local information |
| "Speak English" / "speak Telugu" | Changes the reply language |
| "Show the team" | Opens the live Hero Team pipeline |
| "Pause" / "help" | Stops listening / lists commands |
| **Two claps, two finger snaps,** or "wake up" | Wakes it. While it is talking, two claps cut it short |

- Nothing is approved without the separate word "confirm".
- If it does not know where a hazard is, it asks "Say the town or area" and saves the report only
  after you answer. It never guesses a place.
- The percentage on each finding counts the evidence behind it (live map, live weather, clear
  report, AI). It is not the chance of being right, and never goes above 80%,
  because nobody has checked it in the field. The tamper check simply passes or fails. The rules are in `backend/app/services/assessment.py`.
- The web app starts asleep and sleeps again after 5 unused minutes. Asleep, it ignores everything
  except claps, snaps, and "wake up"; speech is still sent to the server to check for "wake up".
- **Live now** on the Hero Team page follows the agent at work: the data it reads, the AI model it
  uses, and its reply word by word. A page opened part-way through catches up.
- **Hero Team** (`#/team`): 13 original toy heroes, one per agent, show what is running, done,
  failed, not needed, or waiting for a person. Characters are defined in `frontend/src/team/`.
- New field reports are analysed automatically (`AUTO_ANALYZE_FIELD_REPORTS`).
- The hands-free console signs in with the demo Collector account, so anyone near the microphone
  can act as the Collector. Set `ENABLE_DEMO_USERS=false` outside demonstrations.

### 5. Running Tests & Linters

```powershell
# Backend tests & linter
cd backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests

# Frontend type-check & production build
cd frontend
npm run lint
npm run build
```

---

## Documentation

- [System Architecture](docs/architecture.md)
- [Agentic Swarm Design](docs/agent-design.md)
- [Foundation Data Contracts](docs/data-contracts.md)
- [Security & Trust Boundaries](docs/security.md)
- [Voice Pipeline Architecture](docs/voice-pipeline.md)
- [Development Roadmap](docs/development-roadmap.md)

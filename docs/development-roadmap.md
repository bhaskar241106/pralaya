# PRALAYA-X Development Roadmap

## Milestone 1 — Engineering Foundation (Current)
- Monorepo layout, environment config, CI/CD, and documentation
- Core Pydantic v2 schemas and 5-tier trust boundaries
- Async SQLAlchemy + PostGIS-ready schema & Alembic migrations
- LangGraph Central Orchestrator + 5 mock specialist layers
- Provider-independent Voice & AI interfaces (mock implementations)
- JWT + RBAC + Rate Limiting + Audit trail
- React + TypeScript + Vite + Leaflet operational console

## Milestone 2 — Live Voice, Local Inference & Geospatial Enrichment
- Integrate Sarvam Saaras STT & Sarvam Bulbul TTS behind existing provider interfaces
- Integrate Silero VAD & WebRTC/RNNoise audio preprocessing over WebSocket audio streaming
- Enable Ollama local LLM and optional cloud LLM providers with structured JSON output validation
- Seed Andhra Pradesh district/mandal GeoJSON boundaries, hospitals, bridges, and canal networks in PostGIS

## Milestone 3 — Departmental Feeds & Cascading Risk Graph
- Connect authorised read-only weather, gauge, and departmental feeds with provenance verification
- Implement spatial network analysis (inundated road -> disrupted ambulance route -> hospital reachability)
- Add evidence verification workflow and multi-official escalation rules

## Milestone 4 — Hardening & Operational Readiness
- Redis-backed distributed rate limiting and WebSocket pub/sub
- External OIDC/SSO integration for government identity providers
- Load testing, chaos/offline-mode validation, and security penetration testing

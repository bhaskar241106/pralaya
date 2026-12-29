# PRALAYA-X System Architecture

## Overview

PRALAYA-X is structured as a modular monolith in Milestone 1 to avoid premature microservice complexity while preserving strict module boundaries so components can scale independently later.

## Layered Boundaries

1. **API & Transport Layer (`backend/app/api/`)**
   - REST API (`/api/v1/*`) and WebSocket (`/ws/incidents`) endpoints.
   - Performs schema validation, JWT authentication, RBAC checks, and delegates to workflow/service layers.
2. **Workflow Coordinator (`backend/app/workflows/`)**
   - Bridges persistence (`IncidentService`, `AuditService`), orchestration (`SwarmOrchestrator`), and live UI notifications (`OperationalWebSocketManager`).
3. **Agentic Orchestration Layer (`backend/app/agents/`)**
   - Powered by LangGraph `StateGraph` with typed `SwarmGraphState`.
   - Completely decoupled from SQLAlchemy sessions, HTTP requests, and external dispatch channels.
   - Specialist agents operate only through `AgentToolBoundary` and `AIProvider`.
4. **Voice Pipeline (`backend/app/voice/`)**
   - Independent pipeline stages behind replaceable interfaces (`NoiseProcessorProvider`, `VADProvider`, `STTProvider`, `TTSProvider`).
5. **Geospatial Engine (`backend/app/geospatial/`)**
   - Uses Shapely and GeoPandas to represent coordinates, compute proximity to critical infrastructure, and export GeoJSON FeatureCollections.
6. **Persistence & Migrations (`backend/app/database/`, `backend/app/models/`, `backend/alembic/`)**
   - Async SQLAlchemy 2.0 ORM supporting PostgreSQL+PostGIS in deployment and SQLite (`aiosqlite`) for reproducible local development/testing.
7. **Operational Frontend (`frontend/`)**
   - React + TypeScript + Vite + Leaflet situational awareness interface designed in an Arctic White / Midnight Navy / Steel Blue / Restrained Crimson palette.

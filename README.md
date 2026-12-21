# GeoTwin 3D — Automated Digital Twin Generation Platform

**GeoTwin 3D** is an independent, modular platform that enables administrators to generate interactive 3D digital twins of real-world locations with minimal manual intervention.

> **Current Status (Phase 1 — Foundation):**  
> This repository contains the Phase 1 architectural foundation: repository structure, API contracts, FastAPI backend with health checks and a real background job state machine (`queued` -> `running` -> `completed` / `failed`), React + TypeScript + Tailwind + Three.js/R3F admin dashboard and 3D viewer shell, PostgreSQL/PostGIS + Redis + MinIO Docker Compose setup, and automated tests.  
> **Note:** Actual geospatial ingestion, PDF/OCR parsing, procedural 3D geometry generation, and GLB export are scheduled for subsequent phases. In Phase 1, triggering a generation job runs a real background job lifecycle that records honest Phase 1 status without fabricating 3D models or accuracy metrics.

## Generation Modes

1. **Mode A — With Resources**  
   Administrator uploads GeoJSON geographic data, a site/locality PDF plan, and reference photographs.
2. **Mode B — Without Resources**  
   Administrator provides a location name or address, confirms the geocoded boundary/extent, and the system retrieves permitted geospatial, elevation, and imagery data.

Both modes share the same underlying geospatial processing and 3D generation engine.

## Repository Structure

```text
AutomatedGeoTwin/
├── backend/                 # FastAPI backend, job state machine, schemas, tests
├── contracts/               # Shared API contract specification
├── docs/                    # Architecture, data sources, pipeline, accuracy, roadmap
├── frontend/                # React + TypeScript + Vite + Tailwind + R3F admin UI
├── infra/                   # Database initialization scripts (PostGIS)
├── docker-compose.yml       # Local dev stack (Postgres/PostGIS, Redis, MinIO, API, UI)
└── .env.example             # Environment variable template
```

## Quick Start (Docker Compose)

1. Copy the environment template:

   ```bash
   cp .env.example .env
   ```

2. Start all services:

   ```bash
   docker compose up --build
   ```

3. Access the services:
   - **Admin Dashboard & 3D Viewer:** `http://localhost:5173`
   - **FastAPI Backend & Swagger Docs:** `http://localhost:8000/docs`
   - **MinIO Console:** `http://localhost:9001`

## Local Development (Without Docker)

### Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Data Sources & Licences](docs/DATA_SOURCES.md)
- [Generation Pipeline](docs/GENERATION_PIPELINE.md)
- [Accuracy & Validation Framework](docs/ACCURACY_AND_VALIDATION.md)
- [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md)
"# AutomatedGeoTwin"
"# AutomatedGeoTwin"

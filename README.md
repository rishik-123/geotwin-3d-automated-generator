# GeoTwin 3D — Automated Digital Twin Generation Platform

**GeoTwin 3D** is an independent, modular platform that enables administrators to generate, store, inspect, and navigate interactive 3D digital twins of real-world locations with minimal manual intervention.

---

## Implemented Capabilities (Phases 1–8)

1. **Mode A — With Resources**  
   Upload `.geojson` / `.json`, `.pdf` site plans (vector/text/OCR extraction), and reference images (`.jpg`, `.jpeg`, `.png`). Features are validated, georeferenced (with control-point support), merged into a `UnifiedGeographicDataset`, and converted into 3D GLB scenes.
2. **Mode B — Without Resources**  
   Search any location via Nominatim, inspect and confirm the Area of Interest (AOI) on a 2D Leaflet map, and automatically acquire OpenStreetMap buildings, roads, pedestrian paths, parks, water bodies, and Copernicus DEM elevation data.
3. **Phase 5 — Advanced 3D Reconstruction (LiDAR & Photogrammetry)**  
   Ingest `.las`, `.laz`, and `.ply` point clouds (Open3D / laspy) with Poisson or Alpha-Shape surface reconstruction, or run image-based photogrammetry via COLMAP/PyCOLMAP, with optional reference-geometry comparison.
4. **Phase 6 — Interactive 3D & First-Person Viewer**  
   Explore generated GLB models in **Orbit Mode** or ground-level **First-Person Mode** (WASD/Arrows, mouse look, sprint, terrain & building collision), search indexed features, click buildings for provenance metadata, compute A* / GraphHopper routes, and align browser GPS when georeferenced.
5. **Phase 7 — Persistence, Background Jobs & Quality Reports**  
   PostgreSQL/PostGIS persistence for projects, jobs, stage logs, and quality reports; Redis caching and distributed locks; RustFS S3-compatible private object storage; automatic interrupted-job recovery and bounded retries.
6. **Phase 8 — Validation, Performance & Deployment Readiness**  
   Pre-cached First-Person collision/raycasting for smooth navigation, capped in-scene labels, strict HTTP `413` upload size enforcement, security & geodetic accuracy test suite, RustFS Docker Compose configuration, and deployment documentation.

---

## Repository Structure

```text
AutomatedGeoTwin/
├── backend/                 # FastAPI backend, geospatial/3D/LiDAR pipelines, DB & storage services, pytest suite
├── contracts/               # Shared API contract specification
├── docs/                    # Architecture, data sources, pipeline, accuracy, deployment, roadmap
├── frontend/                # React + TypeScript + Vite + Tailwind + Three.js/R3F admin UI & 3D viewer
├── infra/                   # Database initialization scripts (PostGIS)
├── docker-compose.yml       # Local/prod stack (Postgres/PostGIS, Redis, RustFS, FastAPI, Frontend)
└── .env.example             # Environment variable template (no real secrets)
```

---

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and set non-default credentials:
   ```bash
   cp .env.example .env
   ```

2. Start all services:

   ```bash
   docker compose up -d --build
   ```

3. Access the services:
   - **Admin Dashboard & 3D Viewer:** `http://localhost:5173`
   - **FastAPI Backend & Swagger Docs:** `http://localhost:8000/docs`
   - **Readiness Check:** `http://localhost:8000/api/v1/health/ready`
   - **RustFS Console:** `http://localhost:9001`

---

## Local Development (Without Docker for API/UI)

### Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

---

## Testing & Verification

```bash
# Backend unit & integration tests
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend unit tests & production build
cd frontend
npm test
npm run build
```

---

## Accuracy & Data Provenance Principles

GeoTwin 3D distinguishes **source-verified geometry**, **estimated geometry** (e.g., fallback building heights or road widths), **reconstructed geometry** (LiDAR/photogrammetry), and **unreferenced local models**. It never fabricates numerical accuracy percentages or survey-grade claims without reference measurements.

## Documentation

- [Deployment & Operations Guide](docs/DEPLOYMENT.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Data Sources & Licences](docs/DATA_SOURCES.md)
- [Generation Pipeline](docs/GENERATION_PIPELINE.md)
- [Accuracy & Validation Framework](docs/ACCURACY_AND_VALIDATION.md)
- [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md)

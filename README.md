# GeoTwin 3D — Automated Digital Twin Generation Platform

**GeoTwin 3D** is a modular geospatial platform that enables administrators to generate, store, inspect, and navigate interactive 3D digital twins of real-world locations from either uploaded site resources, automated OpenStreetMap/DEM acquisition, or LiDAR/photogrammetry datasets.

---

## Key Capabilities (Phases 1–8)

| Phase / Workflow | Inputs | Output |
| --- | --- | --- |
| **Phase 1 — Platform Foundation** | Admin Dashboard UI, FastAPI contracts, Docker Compose | Health/readiness APIs, background job state machine (`queued` → `running` → `completed`/`failed`), 3D viewer shell |
| **Phase 2 — Geographic Data Acquisition (Mode B)** | Location name or address (Nominatim geocoding + AOI confirmation) | OSM buildings, roads, pedestrian paths, parks, water + Copernicus DEM → `UnifiedGeographicDataset` in PostGIS + 2D Leaflet preview |
| **Phase 3 — Procedural 3D Generation** | Validated `UnifiedGeographicDataset` + DEM | Local metric UTM alignment, extruded buildings, terrain-draped roads, terrain mesh, materials, and validated `.glb` export |
| **Phase 4 — Resource-Based Generation (Mode A)** | `.geojson` / `.json`, `.pdf` site plans (vector/text/OCR), reference images (`.jpg`, `.png`) | Georeferenced & conflict-resolved `UnifiedGeographicDataset` → procedural 3D GLB |
| **Phase 5 — LiDAR & Photogrammetry** | `.las`, `.laz`, `.ply` point clouds, overlapping photos (COLMAP), or `.glb`/`.obj`/`.ply` reference models | Poisson / Ball-Pivoting / Alpha-Shape mesh → validated 3D GLB |
| **Phase 6 — Interactive 3D & FPP Viewer** | Generated GLB + manifest + `UnifiedGeographicDataset` | Orbit & First-Person (WASD/mouse-look, collision, terrain following), search, A* / GraphHopper routing, GPS |
| **Phase 7 — Persistence & Project Management** | PostgreSQL/PostGIS, Redis, RustFS S3 object storage | Persistent projects/jobs/logs, interrupted-job recovery, bounded retries, detailed quality reports |
| **Phase 8 — Validation & Deployment Readiness** | End-to-end tests, security/size checks, FPP optimizations | Verified geodetic/security checks, pre-cached FPP navigation, RustFS Compose stack & deployment guide |

---

## System Architecture

```text
┌───────────────────────────┐        HTTP / REST         ┌──────────────────────────────────┐
│  React + TypeScript UI    │ ◄────────────────────────► │  FastAPI Backend (Python 3.11+)  │
│  • Admin Dashboard        │                            │  • Mode A: GeoJSON / PDF / Image │
│  • Leaflet 2D Map Preview │                            │  • Mode B: Nominatim / Overpass  │
│  • Three.js / R3F 3D/FPP  │                            │  • Phase 3: Procedural GLB       │
└───────────────────────────┘                            │  • Phase 5: Open3D / pycolmap    │
                                                         └───────┬──────────┬──────────┬────┘
                                                                 │          │          │
                                               ┌─────────────────▼──┐  ┌────▼─────┐  ┌─▼──────────────┐
                                               │ PostgreSQL/PostGIS │  │  Redis   │  │ RustFS (S3)    │
                                               │ Projects, Jobs,    │  │ API TTL  │  │ Private Bucket │
                                               │ Spatial Features   │  │ & Locks  │  │ GLBs & Uploads │
                                               └────────────────────┘  └──────────┘  └────────────────┘
```

---

## Access & Authentication (`/admin`)

- **Public Showcase (`/`):** Displays platform capabilities and read-only previews of completed 3D digital twins without exposing creation, upload, or job-log tools.
- **Admin Studio (`/admin`):** Protected by HMAC-SHA256 bearer-token authentication (`POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout`). Configure `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and `AUTH_SECRET_KEY` in `.env` or Coolify environment variables. See [docs/AUTHENTICATION.md](docs/AUTHENTICATION.md).

---

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, Leaflet, Three.js, React Three Fiber, React Three Drei
- **Backend & Geospatial:** Python 3.11+, FastAPI, Pydantic, GeoPandas, Shapely, PyProj, Rasterio, PyMuPDF, OpenCV, Tesseract OCR
- **3D & Reconstruction:** Trimesh, Open3D, `laspy`, `pycolmap` (COLMAP SfM)
- **Infrastructure:** PostgreSQL 16 + PostGIS 3.4, Redis 7, RustFS (S3-compatible private object storage), Docker & Docker Compose

---

## Repository Structure

```text
AutomatedGeoTwin/
├── backend/                 # FastAPI app, geospatial/3D/LiDAR pipelines, DB & RustFS services, pytest suite
├── contracts/               # Shared API contract specification
├── docs/                    # Architecture, data sources, pipeline, accuracy, deployment, roadmap
├── frontend/                # React + TypeScript + Vite + Tailwind + Three.js/R3F admin UI & 3D viewer
├── infra/                   # PostgreSQL/PostGIS initialization scripts
├── docker-compose.yml       # Full stack (PostGIS, Redis, RustFS, FastAPI, Frontend)
└── .env.example             # Environment variable template (no real secrets)
```

---

## Quick Start

### Option 1: Docker Compose (Recommended)

1. Copy `.env.example` to `.env` and configure non-default credentials:
   ```bash
   cp .env.example .env
   ```
2. Build and start all services:
   ```bash
   docker compose up -d --build
   ```
3. Open the services:
   - **Admin Dashboard & 3D Viewer:** `http://localhost:5173`
   - **FastAPI Swagger Docs:** `http://localhost:8000/docs`
   - **Readiness Check:** `http://localhost:8000/api/v1/health/ready`
   - **RustFS Console:** `http://localhost:9001`

### Option 2: Hybrid Local Development

Run `postgres`, `redis`, and `rustfs` in Docker (`docker compose up -d postgres redis rustfs`), then run the backend and frontend locally:

#### Backend

```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

#### Frontend

```bash
# Frontend
cd frontend
npm install
npm run dev
```

---

## Core API Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/health` & `GET /api/v1/health/ready` | Liveness and PostgreSQL / Redis / RustFS readiness checks |
| `GET /api/v1/health/storage` | Live RustFS bucket object count and total stored bytes |
| `POST /api/v1/geo/geocode` & `POST /api/v1/geo/validate-aoi` | Nominatim location search and AOI bounding-box validation |
| `POST /api/v1/resources/upload` | Mode A upload (`.geojson`, `.json`, `.pdf`, `.jpg`, `.png`) to RustFS |
| `POST /api/v1/jobs` & `GET /api/v1/jobs/{job_id}` | Create, poll, and retry background generation jobs |
| `GET /api/v1/projects` & `GET /api/v1/projects/overview` | Persistent project history, filtering, and dashboard KPIs |
| `POST /api/v1/reconstruction/sessions` | Phase 5 LiDAR / photogrammetry / reference-model reconstruction |

---

## Testing & Build Verification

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

- **Source-verified**, **estimated** (e.g., fallback building heights or road widths), **reconstructed** (LiDAR/photogrammetry), and **unreferenced local** geometries are tracked separately in every quality report.
- Numerical accuracy percentages or survey-grade claims are never fabricated without ground-truth reference measurements.
- Credentials, API keys, and `.env` files remain strictly on the backend and are excluded from version control via `.gitignore`.

---

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Data Sources & Licences](docs/DATA_SOURCES.md)
- [Generation Pipeline](docs/GENERATION_PIPELINE.md)
- [Accuracy & Validation Framework](docs/ACCURACY_AND_VALIDATION.md)
- [Deployment & Operations Guide](docs/DEPLOYMENT.md)
- [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md)

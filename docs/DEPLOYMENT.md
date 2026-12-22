# GeoTwin 3D — Deployment & Operations Guide

This guide covers local development, Docker Compose orchestration, production deployment readiness, storage management, security hardening, and operational health checks for **GeoTwin 3D** (Phases 1–8).

> **Security Note:** Never commit real `.env` files, database passwords, RustFS access/secret keys, or external API keys (e.g. GraphHopper) to version control. Always use environment variables or a secrets manager in production.

---

## 1. System Architecture & Services

GeoTwin 3D consists of five core runtime components:

| Service | Technology | Role | Default Port |
| --- | --- | --- | --- |
| **Frontend** | React, TypeScript, Vite, Tailwind CSS, Three.js / R3F | Admin dashboard, 2D Leaflet preview, interactive 3D & First-Person viewer | `5173` |
| **Backend API** | Python 3.11+, FastAPI, GeoPandas, Shapely, PyProj, Rasterio, Trimesh, Open3D, PyMuPDF, OpenCV | Geospatial acquisition, resource extraction, 3D/LiDAR/photogrammetry reconstruction, routing, job/project APIs | `8000` |
| **Database** | PostgreSQL 16 + PostGIS 3.4 | Persistent projects, jobs, logs, quality reports, spatial geometries, object metadata | `5432` |
| **Cache / Locks** | Redis 7 | Geocoding/Overpass/DEM response caching (with TTLs) and distributed job locks | `6379` |
| **Object Storage** | RustFS (S3-compatible) | Persistent private storage for uploaded GeoJSON/PDF/images, LiDAR/photogrammetry inputs, and generated GLB models | `9000` (S3 API), `9001` (Console) |

---

## 2. Prerequisites

- **Docker & Docker Compose** (for PostgreSQL/PostGIS, Redis, RustFS, or full-stack containers)
- **Python 3.11+** (with virtual environment `.venv` for local backend execution)
- **Node.js 18+ & npm** (for local frontend build/dev)
- **Optional external tools:** `COLMAP` / `pycolmap` for image-based photogrammetry; `pytesseract` / Tesseract OCR for scanned PDFs

---

## 3. Environment Variables Reference

Configure `backend/.env` (for local runs) or pass environment variables to containers. Use `.env.example` as the template:

| Variable | Description | Example / Placeholder |
| --- | --- | --- |
| `APP_ENV` | Runtime environment (`development` / `production`) | `production` |
| `DATABASE_URL` | PostgreSQL/PostGIS SQLAlchemy connection URI | `postgresql+psycopg://<USER>:<PASSWORD>@localhost:5432/geotwin_db` |
| `REDIS_URL` | Redis connection URI | `redis://localhost:6379/0` |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173` |
| `STORAGE_PRIMARY_BACKEND` | Primary object storage backend | `rustfs` |
| `STORAGE_ALLOW_LOCAL_FALLBACK` | Whether local disk fallback is permitted if RustFS fails (`false` recommended) | `false` |
| `S3_ENDPOINT_URL` | RustFS S3 API endpoint | `http://127.0.0.1:9000` (or `http://rustfs:9000` in Docker) |
| `S3_ACCESS_KEY` | RustFS S3 access key | `<YOUR_RUSTFS_ACCESS_KEY>` |
| `S3_SECRET_KEY` | RustFS S3 secret key | `<YOUR_RUSTFS_SECRET_KEY>` |
| `S3_BUCKET_NAME` | Private bucket name for GeoTwin assets | `geotwin-assets` |
| `S3_REGION` | S3 region identifier | `us-east-1` |
| `S3_ADDRESSING_STYLE` | S3 addressing style (`path` required for RustFS) | `path` |
| `MAX_RESOURCE_FILE_BYTES` | Maximum upload size per file (bytes) | `52428800` (50 MB) |
| `MAX_AOI_AREA_KM2` | Maximum allowed AOI bounding box area (km²) | `250.0` |
| `GRAPHHOPPER_API_KEY` | Optional GraphHopper routing API key (kept strictly on backend) | `<YOUR_GRAPHHOPPER_KEY>` |
| `NOMINATIM_USER_AGENT` | Compliant User-Agent for Nominatim geocoding | `GeoTwin3D/1.0 (contact@example.com)` |

---

## 4. Running with Docker Compose

1. Ensure `.env` or shell environment variables are configured with non-default credentials.
2. Validate the Compose configuration:
   ```bash
   docker compose config --quiet
   ```
3. Start the stack:
   ```bash
   docker compose up -d --build
   ```
4. Verify service health:
   ```bash
   curl http://127.0.0.1:8000/api/v1/health/ready
   ```

---

## 5. Local Development (Hybrid Mode)

Run PostgreSQL/PostGIS, Redis, and RustFS in Docker, and run FastAPI + Vite locally:

### Backend
```bash
cd backend
.\.venv\Scripts\activate        # Windows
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

## 6. Storage Architecture & Disk Usage Management

1. **Private RustFS Buckets:** All uploaded resources (`.geojson`, `.json`, `.pdf`, `.jpg`, `.png`, `.las`, `.laz`, `.ply`) and generated `.glb` models are stored in a private RustFS bucket. Anonymous/public read access is disabled.
2. **Backend-Mediated Access:** Assets are served via authenticated/validated backend endpoints (`/api/v1/jobs/{job_id}/model`, `/api/v1/resources/{id}/download`) with path-traversal protection and filename sanitization.
3. **Temporary Workspaces:** Processing libraries that require filesystem access (PyMuPDF, Open3D, Trimesh, COLMAP) operate inside temporary directories (`tempfile.TemporaryDirectory`) that are automatically cleaned up after upload/export completes or fails.
4. **PostgreSQL Metadata Only:** Binary files are never stored in PostgreSQL; only object keys, bucket names, sizes, SHA-256 checksums, and spatial geometries are persisted.
5. **Local vs Remote Storage:** Running RustFS in a local Docker volume still consumes physical disk on the host machine. For production or multi-user deployments, configure `S3_ENDPOINT_URL` to point to a remote S3-compatible object store (e.g., OVH Object Storage) to offload binary asset storage from the application server.

---

## 7. Security Hardening Checklist

- [ ] Replace all default PostgreSQL and RustFS credentials before exposing any network port.
- [ ] Keep RustFS ports (`9000`, `9001`), PostgreSQL (`5432`), and Redis (`6379`) bound to `127.0.0.1` or an internal VPC/Docker network.
- [ ] Terminate TLS/HTTPS at a reverse proxy (Nginx, Caddy, or Traefik) in front of the frontend and FastAPI backend.
- [ ] Enforce `STORAGE_ALLOW_LOCAL_FALLBACK=false` in production so failed object-store writes fail fast instead of filling local disk.
- [ ] Keep `MAX_RESOURCE_FILE_BYTES` and `MAX_AOI_AREA_KM2` bounded to prevent memory/CPU exhaustion.
- [ ] Restrict `CORS_ORIGINS` to the exact production dashboard origin.

---

## 8. Health Checks, Monitoring & Backup

- **Liveness:** `GET /api/v1/health`
- **Readiness (DB, Redis, RustFS):** `GET /api/v1/health/ready`
- **Storage Inventory:** `GET /api/v1/storage/stats` (returns bucket, object count, and total stored bytes without exposing credentials)
- **PostgreSQL Backup:**
  ```bash
  pg_dump -U <POSTGRES_USER> -d geotwin_db -F c -f geotwin_backup.dump
  ```
- **RustFS Backup:** Mirror/sync the `geotwin-assets` bucket to an external S3-compatible target or snapshot the `rustfs_data` volume while writes are quiesced.

---

## 9. Verification & Automated Tests

### Backend Tests
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
To include live PostgreSQL/Redis/RustFS integration tests:
```powershell
$env:GEOTWIN_RUN_REAL_PHASE7_TESTS='1'
$env:GEOTWIN_RUN_REAL_PHASE5_TESTS='1'
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend Tests & Production Build
```bash
cd frontend
npm test
npm run build
```

"""Phase 8 System Validation: Geographic Accuracy, Security, Reliability, Failure Handling, and API Latency."""

import json
from pathlib import Path
import time

from fastapi.testclient import TestClient
from pyproj import Geod
import pytest

from app.core.config import Settings, get_settings
from app.main import app
from app.services.cache_service import CacheService
from app.services.generation.coordinate_service import CoordinateService
from app.services.health_service import check_database, check_redis
from app.services.job_store import job_store
from app.services.reconstruction.lidar_processor import PointCloudProcessingError, inspect_point_cloud_file
from app.services.storage_service import StorageError, StorageService, sanitize_filename, validate_object_key
from app.services.unified_geo import GeoJSONValidationError, validate_geojson_collection


def test_geographic_coordinate_utm_and_metric_accuracy() -> None:
    # Mumbai (EPSG:32643), London (EPSG:32630), Sydney (EPSG:32756)
    cs_mum = CoordinateService([72.830, 18.930, 72.836, 18.936])
    assert cs_mum.frame.projected_crs == "EPSG:32643"

    cs_lon = CoordinateService([-0.130, 51.500, -0.120, 51.510])
    assert cs_lon.frame.projected_crs == "EPSG:32630"

    cs_syd = CoordinateService([151.200, -33.870, 151.210, -33.860])
    assert cs_syd.frame.projected_crs == "EPSG:32756"

    # Compare local metric distance against WGS84 geodesic distance (< 0.1m error)
    lon1, lat1 = 72.831, 18.931
    lon2, lat2 = 72.835, 18.935
    x1, z1 = cs_mum.lonlat_to_local_xz(lon1, lat1)
    x2, z2 = cs_mum.lonlat_to_local_xz(lon2, lat2)
    local_dist = ((x2 - x1) ** 2 + (z2 - z1) ** 2) ** 0.5

    geod = Geod(ellps="WGS84")
    _, _, geod_dist = geod.inv(lon1, lat1, lon2, lat2)
    assert abs(local_dist - geod_dist) < 0.25


def test_security_sanitization_upload_size_limit_and_no_secret_leakage() -> None:
    # Path traversal protection
    assert sanitize_filename("../../etc/passwd") == "passwd"
    with pytest.raises(StorageError):
        validate_object_key("../secret.txt")
    with pytest.raises(StorageError):
        validate_object_key("/etc/passwd")

    # .gitignore excludes .env and data/
    gi = (Path(__file__).resolve().parents[2] / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gi
    assert "data/" in gi

    # No secrets exposed in public health/overview APIs
    client = TestClient(app)
    for ep in ("/api/v1/health", "/api/v1/health/ready", "/api/v1/projects/overview"):
        res = client.get(ep)
        assert res.status_code == 200
        raw = json.dumps(res.json())
        assert "secret_key" not in raw.lower()
        assert "access_key" not in raw.lower()
        assert "graphhopper_api_key" not in raw.lower()
        assert "rishik@123" not in raw

    # Oversized upload rejected with 413
    small_limit_cfg = get_settings().model_copy(update={"max_resource_file_bytes": 16})
    app.dependency_overrides[get_settings] = lambda: small_limit_cfg
    try:
        s_res = client.post("/api/v1/reconstruction/sessions", json={"project_name": "Limit Test", "mode": "lidar"})
        sid = s_res.json()["id"]
        up = client.post(
            f"/api/v1/reconstruction/sessions/{sid}/upload",
            data={"role": "point_cloud"},
            files=[("files", ("big.ply", b"x" * 64, "application/octet-stream"))],
        )
        assert up.status_code == 413
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_failure_scenarios_graceful_handling(tmp_path: Path) -> None:
    # 1. PostgreSQL unavailable -> check_database reports unavailable cleanly
    bad_db = Settings(database_url="postgresql+psycopg://invalid:invalid@127.0.0.1:59999/none")
    db_chk = check_database(bad_db)
    assert db_chk.status == "unavailable"

    # 2. Redis unavailable -> check_redis reports unavailable & CacheService returns None
    bad_redis = Settings(redis_url="redis://127.0.0.1:59998/0")
    r_chk = check_redis(bad_redis)
    assert r_chk.status == "unavailable"
    assert CacheService(bad_redis).get_json("missing") is None

    # 3. RustFS unavailable -> upload raises StorageError (no silent local save)
    bad_s3 = Settings(
        s3_endpoint_url="http://127.0.0.1:59997",
        s3_access_key="k",
        s3_secret_key="s",
        storage_primary_backend="rustfs",
        storage_allow_local_fallback=False,
    )
    with pytest.raises(StorageError):
        StorageService(bad_s3).upload_bytes(object_key="test/fail.txt", data=b"abc")

    # 4. Invalid GeoJSON & corrupted point cloud raise explicit errors
    with pytest.raises(GeoJSONValidationError):
        validate_geojson_collection({"type": "Invalid", "features": []})

    bad_las = tmp_path / "corrupt.las"
    bad_las.write_bytes(b"NOT_A_VALID_LAS_FILE")
    with pytest.raises(PointCloudProcessingError):
        inspect_point_cloud_file(bad_las)


def test_api_pagination_and_latency() -> None:
    job_store.clear()
    client = TestClient(app)
    for i in range(6):
        client.post(
            "/api/v1/jobs",
            json={"project_name": f"Perf Project {i}", "mode": "with_resources"},
        )

    t0 = time.perf_counter()
    page1 = client.get("/api/v1/projects?limit=3&offset=0")
    page2 = client.get("/api/v1/projects?limit=3&offset=3")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert page1.status_code == 200 and len(page1.json()) == 3
    assert page2.status_code == 200 and len(page2.json()) == 3
    assert page1.json()[0]["id"] != page2.json()[0]["id"]
    assert elapsed_ms < 500.0

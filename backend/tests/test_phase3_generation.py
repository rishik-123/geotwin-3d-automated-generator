"""Fixture-based unit tests for Phase 3 Automated 3D Generation Engine."""

import io
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import trimesh

from app.core.config import Settings
from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.generation_service import run_3d_generation_pipeline
from app.services.job_store import job_store
from app.services.providers.elevation import TerrainMetadata
from app.services.storage_service import StorageService
from app.services.unified_geo import UnifiedGeographicDataset, ValidationStats


def _fixture_dataset(*, with_dem: bool = True) -> UnifiedGeographicDataset:
    bbox = [72.8320, 18.9310, 72.8340, 18.9330]
    terrain = (
        TerrainMetadata(
            source_name="Copernicus DEM GLO-90 (Fixture)",
            licence="Copernicus",
            resolution_m=90.0,
            crs="EPSG:4326",
            acquisition_date="2026-12-21T00:00:00Z",
            coverage_bbox=bbox,
            min_elevation_m=10.0,
            max_elevation_m=18.0,
            mean_elevation_m=14.0,
            sample_count=4,
            grid_elevations=[[10.0, 12.0], [14.0, 18.0]],
            status="available",
            detail="Fixture 2x2 DEM",
        )
        if with_dem
        else None
    )

    return UnifiedGeographicDataset(
        aoi_bbox=bbox,
        original_crs="EPSG:4326",
        normalized_crs="EPSG:32643",
        buildings={
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [72.8324, 18.9314],
                                [72.8327, 18.9314],
                                [72.8327, 18.9317],
                                [72.8324, 18.9317],
                                [72.8324, 18.9314],
                            ]
                        ],
                    },
                    "properties": {
                        "osm_id": "way/101",
                        "name": "St. Thomas Cathedral",
                        "amenity": "place_of_worship",
                        "category": "church",
                        "height_m": 24.0,
                        "height_source": "source_verified",
                    },
                },
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "MultiPolygon",
                        "coordinates": [
                            [[[72.8330, 18.9314], [72.8332, 18.9314], [72.8332, 18.9316], [72.8330, 18.9316], [72.8330, 18.9314]]],
                            [[[72.8333, 18.9314], [72.8335, 18.9314], [72.8335, 18.9316], [72.8333, 18.9316], [72.8333, 18.9314]]],
                        ],
                    },
                    "properties": {
                        "osm_id": "relation/102",
                        "name": "City Hospital",
                        "amenity": "hospital",
                        "category": "hospital",
                        "height_m": 16.0,
                        "height_source": "estimated",
                    },
                },
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [72.8324, 18.9320],
                                [72.8326, 18.9320],
                                [72.8326, 18.9322],
                                [72.8324, 18.9322],
                                [72.8324, 18.9320],
                            ]
                        ],
                    },
                    "properties": {
                        "osm_id": "way/103",
                        "category": "yes",
                        "height_m": None,
                        "height_source": "missing",
                    },
                },
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [72.8325, 18.9325]},
                    "properties": {"osm_id": "node/104"},
                },
            ],
        },
        roads={
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[72.8322, 18.9312], [72.8338, 18.9312]],
                    },
                    "properties": {"osm_id": "way/201", "highway": "primary", "is_pedestrian": False, "width": "12 m"},
                },
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "MultiLineString",
                        "coordinates": [
                            [[72.8322, 18.9324], [72.8330, 18.9324]],
                            [[72.8330, 18.9324], [72.8336, 18.9326]],
                        ],
                    },
                    "properties": {"osm_id": "way/202", "highway": "footway", "is_pedestrian": True},
                },
            ],
        },
        open_spaces={
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [72.8328, 18.9320],
                                [72.8332, 18.9320],
                                [72.8332, 18.9323],
                                [72.8328, 18.9323],
                                [72.8328, 18.9320],
                            ]
                        ],
                    },
                    "properties": {"osm_id": "way/301", "feature_layer": "park_or_open_space", "name": "Horniman Circle Gardens"},
                },
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [72.8333, 18.9320],
                                [72.8336, 18.9320],
                                [72.8336, 18.9323],
                                [72.8333, 18.9323],
                                [72.8333, 18.9320],
                            ]
                        ],
                    },
                    "properties": {"osm_id": "way/302", "feature_layer": "water", "name": "Pond"},
                },
            ],
        },
        pois={
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [72.8330, 18.9321]},
                    "properties": {"feature_layer": "tree", "osm_id": "node/401", "category": "tree"},
                }
            ],
        },
        terrain=terrain,
        validation_stats=ValidationStats(
            buildings_count=3, roads_count=2, pedestrian_paths_count=1, parks_count=1, water_count=1, trees_count=1
        ),
    )


def test_coordinate_service_metric_alignment() -> None:
    cs = CoordinateService([72.8320, 18.9310, 72.8340, 18.9330], projected_crs="EPSG:32643")
    assert 150.0 < cs.frame.width_m < 260.0
    assert 180.0 < cs.frame.depth_m < 260.0
    cx, cz = cs.lonlat_to_local_xz(cs.frame.origin_lon, cs.frame.origin_lat)
    assert abs(cx) < 0.01
    assert abs(cz) < 0.01


def test_buildings_roads_terrain_environment_and_glb_export(tmp_path: Path) -> None:
    ds = _fixture_dataset(with_dem=True)
    cfg = Settings(
        local_models_dir=str(tmp_path / "models"),
        local_temp_dir=str(tmp_path / "tmp"),
        storage_primary_backend="local",
        storage_allow_local_fallback=True,
        terrain_grid_resolution=10,
    )
    storage = StorageService(cfg)

    manifest = run_3d_generation_pipeline(
        dataset=ds,
        project_id="proj-1",
        dataset_job_id="ds-1",
        generation_job_id="gen-1",
        settings=cfg,
        storage=storage,
    )

    assert manifest.building_count == 3
    assert manifest.skipped_features == 1
    assert manifest.road_count == 1
    assert manifest.path_count == 1
    assert manifest.water_count == 1
    assert manifest.park_count == 1
    assert manifest.tree_count >= 1
    assert manifest.terrain_info.terrain_derived is True
    assert manifest.provenance_summary["buildings_source_verified_heights"] == 1
    assert manifest.provenance_summary["buildings_estimated_level_heights"] == 1
    assert manifest.provenance_summary["buildings_estimated_fallback_heights"] == 1
    assert any(l.text == "St. Thomas Cathedral" and l.category == "religious" for l in manifest.labels)
    assert any(l.text == "City Hospital" and l.category == "hospital" for l in manifest.labels)
    assert manifest.export_file_size_bytes > 500

    glb_bytes = storage.load_glb("gen-1")
    assert glb_bytes is not None
    assert glb_bytes[:4] == b"glTF"

    reloaded = trimesh.load(io.BytesIO(glb_bytes), file_type="glb")
    assert isinstance(reloaded, trimesh.Scene)
    assert len(reloaded.geometry) >= 7
    bounds = reloaded.bounds
    assert bounds is not None
    assert bounds[1][1] > 24.0


def test_missing_dem_uses_flat_ground_fallback(tmp_path: Path) -> None:
    ds = _fixture_dataset(with_dem=False)
    cfg = Settings(
        local_models_dir=str(tmp_path / "models"),
        local_temp_dir=str(tmp_path / "tmp"),
        storage_primary_backend="local",
        storage_allow_local_fallback=True,
        terrain_grid_resolution=8,
    )
    manifest = run_3d_generation_pipeline(
        dataset=ds,
        project_id="proj-2",
        dataset_job_id="ds-2",
        generation_job_id="gen-2",
        settings=cfg,
        storage=StorageService(cfg),
    )
    assert manifest.terrain_info.terrain_derived is False
    assert "Flat-Ground Fallback" in manifest.terrain_info.source_name
    assert manifest.terrain_info.vertex_count == 64


def test_storage_service_s3_upload_when_configured(tmp_path: Path) -> None:
    cfg = Settings(
        local_models_dir=str(tmp_path / "models"),
        local_temp_dir=str(tmp_path / "tmp"),
        s3_endpoint_url="http://127.0.0.1:9000",
        s3_access_key="test-key",
        s3_secret_key="test-secret",
        s3_bucket_name="geotwin-test",
    )
    mock_client = MagicMock()
    mock_client.head_object.return_value = {"ContentLength": 12, "ETag": '"abc"'}
    with patch("app.services.storage_service.boto3.client", return_value=mock_client):
        storage = StorageService(cfg)
        backend, ref = storage.save_glb("job-s3", b"glTF\x02\x00\x00\x00test")
    assert backend == "rustfs"
    assert ref == "models/job-s3/scene.glb"
    mock_client.upload_fileobj.assert_called_once()


def test_api_3d_generation_endpoints_success_and_missing_dataset(client: TestClient, tmp_path: Path) -> None:
    res_404 = client.post("/api/v1/jobs/does-not-exist/generate-3d")
    assert res_404.status_code == 404

    from app.schemas.job import JobCreateRequest, WithoutResourcesInput

    req = JobCreateRequest(
        project_name="API 3D Test",
        mode="without_resources",
        without_resources=WithoutResourcesInput(query="Fort Mumbai", bbox=[72.832, 18.931, 72.834, 18.933], confirmed=True),
    )
    ds_job = job_store.create_job(req)
    job_store.update_job(ds_job.id, status="completed", progress_percent=100, completed=True)
    job_store.set_dataset(ds_job.id, _fixture_dataset(with_dem=True))

    with patch("app.services.storage_service.StorageService.upload_file") as mock_up, patch(
        "app.services.storage_service.StorageService.load_glb",
        return_value=b"glTF\x02\x00\x00\x00mocked-glb",
    ):
        from datetime import datetime, timezone
        from app.services.storage_service import StoredObjectMetadata

        mock_up.return_value = StoredObjectMetadata(
            bucket="geotwin-assets",
            object_key=f"models/mock/scene.glb",
            storage_backend="rustfs",
            size_bytes=18,
            content_type="model/gltf-binary",
            sha256="deadbeef",
            uploaded_at=datetime.now(timezone.utc),
        )
        gen_res = client.post(f"/api/v1/jobs/{ds_job.id}/generate-3d")
        assert gen_res.status_code == 202
        gen_id = gen_res.json()["id"]

        final_job = None
        for _ in range(30):
            r = client.get(f"/api/v1/jobs/{gen_id}")
            assert r.status_code == 200
            final_job = r.json()
            if final_job["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)

        assert final_job is not None
        assert final_job["status"] == "completed"
        assert final_job["model_url"] == f"/api/v1/jobs/{gen_id}/model"

        manifest_res = client.get(f"/api/v1/jobs/{gen_id}/manifest")
        assert manifest_res.status_code == 200
        assert manifest_res.json()["building_count"] == 3

        model_res = client.get(f"/api/v1/jobs/{gen_id}/model")
        assert model_res.status_code == 200
        assert model_res.headers["content-type"] == "model/gltf-binary"
        assert model_res.content.startswith(b"glTF")

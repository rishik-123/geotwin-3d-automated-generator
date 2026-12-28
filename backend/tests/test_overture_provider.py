"""Tests for Overture Maps GeoParquet provider, AOI filtering, normalization, deduplication, and OSM fallback."""

import asyncio
from pathlib import Path
from typing import Any

import duckdb
import httpx
import pytest

from app.core.config import Settings
from app.schemas.job import JobCreateRequest, WithoutResourcesInput
from app.services.cache_service import CacheService
from app.services.generation.building_generator import generate_buildings
from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.material_service import MaterialService
from app.services.generation.terrain_generator import generate_terrain_surface
from app.services.job_store import JobStore
from app.services.providers.elevation import ElevationProvider, TerrainMetadata
from app.services.providers.overpass import OSMProvider, OSMRawResult
from app.services.providers.overture import (
    OvertureError,
    OvertureMapsProvider,
    OvertureProvider,
    OvertureRawResult,
    _load_duckdb_extensions,
)
from app.services.unified_geo import build_unified_dataset
from app.services.worker import execute_generation_job


def _create_local_overture_parquet_dir(tmp_path: Path) -> Path:
    """Create local GeoParquet files matching Overture 2026-12-16.0 schema for offline DuckDB tests."""
    b_path = tmp_path / "building.parquet"
    p_path = tmp_path / "building_part.parquet"
    con = duckdb.connect(":memory:")
    _load_duckdb_extensions(con, allow_install=True)
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                (
                    'ov-bldg-1',
                    {{'primary': 'Horniman Heritage Hall'}},
                    22.5::DOUBLE,
                    NULL::DOUBLE,
                    FALSE,
                    6::INTEGER,
                    0::INTEGER,
                    0::INTEGER,
                    'civic',
                    'public',
                    '#d9c7a8',
                    'stone',
                    'slate',
                    'gabled',
                    90.0::DOUBLE,
                    'along',
                    '#445566',
                    3.2::DOUBLE,
                    TRUE,
                    [{{'property': '', 'dataset': 'osm', 'license': 'ODbL', 'record_id': 'w1', 'update_time': '2026-01-01', 'confidence': 0.95, 'between': NULL::DOUBLE[], 'provider': NULL::VARCHAR, 'resource': NULL::VARCHAR, 'version': NULL::VARCHAR}}],
                    ST_GeomFromText('POLYGON((72.8330 18.9310, 72.8334 18.9310, 72.8334 18.9314, 72.8330 18.9314, 72.8330 18.9310))'),
                    {{'xmin': 72.8330, 'ymin': 18.9310, 'xmax': 72.8334, 'ymax': 18.9314}}
                ),
                (
                    'ov-bldg-2',
                    {{'primary': NULL::VARCHAR}},
                    NULL::DOUBLE,
                    NULL::DOUBLE,
                    FALSE,
                    NULL::INTEGER,
                    NULL::INTEGER,
                    NULL::INTEGER,
                    'residential',
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::DOUBLE,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::DOUBLE,
                    FALSE,
                    [{{'property': '', 'dataset': 'msft', 'license': 'CDLA', 'record_id': 'm2', 'update_time': '2026-01-01', 'confidence': 0.85, 'between': NULL::DOUBLE[], 'provider': NULL::VARCHAR, 'resource': NULL::VARCHAR, 'version': NULL::VARCHAR}}],
                    ST_GeomFromText('POLYGON((72.8340 18.9320, 72.8343 18.9320, 72.8343 18.9323, 72.8340 18.9323, 72.8340 18.9320))'),
                    {{'xmin': 72.8340, 'ymin': 18.9320, 'xmax': 72.8343, 'ymax': 18.9323}}
                ),
                (
                    'ov-underground',
                    {{'primary': 'Subway Concourse'}},
                    5.0::DOUBLE,
                    NULL::DOUBLE,
                    TRUE,
                    1::INTEGER,
                    1::INTEGER,
                    -1::INTEGER,
                    'transportation',
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::DOUBLE,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::DOUBLE,
                    FALSE,
                    NULL,
                    ST_GeomFromText('POLYGON((72.8331 18.9311, 72.8333 18.9311, 72.8333 18.9313, 72.8331 18.9313, 72.8331 18.9311))'),
                    {{'xmin': 72.8331, 'ymin': 18.9311, 'xmax': 72.8333, 'ymax': 18.9313}}
                ),
                (
                    'ov-outside-aoi',
                    {{'primary': 'Far Away Tower'}},
                    40.0::DOUBLE,
                    NULL::DOUBLE,
                    FALSE,
                    10::INTEGER,
                    0::INTEGER,
                    0::INTEGER,
                    'commercial',
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::DOUBLE,
                    NULL::VARCHAR,
                    NULL::VARCHAR,
                    NULL::DOUBLE,
                    FALSE,
                    NULL,
                    ST_GeomFromText('POLYGON((72.9000 19.0000, 72.9010 19.0000, 72.9010 19.0010, 72.9000 19.0010, 72.9000 19.0000))'),
                    {{'xmin': 72.9000, 'ymin': 19.0000, 'xmax': 72.9010, 'ymax': 19.0010}}
                )
            ) AS t(
                id, names, height, min_height, is_underground, num_floors, num_floors_underground,
                min_floor, subtype, class, facade_color, facade_material, roof_material, roof_shape,
                roof_direction, roof_orientation, roof_color, roof_height, has_parts, sources, geometry, bbox
            )
        ) TO '{b_path.as_posix()}' (FORMAT PARQUET)
        """
    )
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                (
                    'ov-part-1',
                    'ov-bldg-1',
                    {{'primary': 'Tower Spire'}},
                    30.0::DOUBLE,
                    15.0::DOUBLE,
                    FALSE,
                    8::INTEGER,
                    0::INTEGER,
                    4::INTEGER,
                    '#d9c7a8',
                    'stone',
                    'slate',
                    'pyramidal',
                    0.0::DOUBLE,
                    NULL::VARCHAR,
                    '#445566',
                    4.0::DOUBLE,
                    NULL,
                    ST_GeomFromText('POLYGON((72.8331 18.9311, 72.8333 18.9311, 72.8333 18.9313, 72.8331 18.9313, 72.8331 18.9311))'),
                    {{'xmin': 72.8331, 'ymin': 18.9311, 'xmax': 72.8333, 'ymax': 18.9313}}
                )
            ) AS t(
                id, building_id, names, height, min_height, is_underground, num_floors, num_floors_underground,
                min_floor, facade_color, facade_material, roof_material, roof_shape, roof_direction,
                roof_orientation, roof_color, roof_height, sources, geometry, bbox
            )
        ) TO '{p_path.as_posix()}' (FORMAT PARQUET)
        """
    )
    con.close()
    return tmp_path


class _InMemoryCache(CacheService):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._mem: dict[str, Any] = {}

    def get_json(self, key: str) -> Any:
        return self._mem.get(key)

    def set_json(self, key: str, value: Any, ttl_seconds: int | None = None) -> bool:
        import json
        self._mem[key] = json.loads(json.dumps(value))
        return True


def test_overture_provider_aoi_filtering_parts_and_caching(tmp_path: Path) -> None:
    parquet_dir = _create_local_overture_parquet_dir(tmp_path)
    settings = Settings(redis_url="redis://127.0.0.1:63999/0", overture_auto_discover_release=False)
    cache = _InMemoryCache(settings)

    provider = OvertureMapsProvider(
        settings,
        cache,
        parquet_uri_builder=lambda _rel, ftype: (parquet_dir / f"{ftype}.parquet").as_posix(),
    )

    bbox = [72.8325, 18.9305, 72.8350, 18.9330]
    res1 = provider.fetch_area_buildings(bbox)
    assert res1.cached is False
    assert res1.release_version == settings.overture_release
    ids = {b["id"] for b in res1.buildings}
    assert ids == {"ov-bldg-1", "ov-bldg-2"}
    assert "ov-outside-aoi" not in ids
    assert "ov-underground" not in ids
    assert len(res1.building_parts) == 1
    assert res1.building_parts[0]["building_id"] == "ov-bldg-1"

    # Second call hits AOI cache
    res2 = provider.fetch_area_buildings(bbox)
    assert res2.cached is True
    assert len(res2.buildings) == 2


def test_overture_stac_discovery_fallback() -> None:
    settings = Settings(redis_url="redis://127.0.0.1:63999/0", overture_release="2026-12-16.0")
    cache = CacheService(settings)

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    provider = OvertureMapsProvider(settings, cache, http_client=client)
    assert provider.resolve_release() == "2026-12-16.0"


def test_unified_geo_deduplication_enrichment_and_missing_attrs() -> None:
    bbox = [72.8325, 18.9305, 72.8350, 18.9330]
    osm_elements = [
        # Overlaps heavily with ov-bldg-1 -> should merge and enrich amenity/name
        {
            "type": "way",
            "id": 1001,
            "tags": {"building": "yes", "amenity": "place_of_worship", "name": "OSM Masjid"},
            "geometry": [
                {"lon": 72.83301, "lat": 18.93101},
                {"lon": 72.83339, "lat": 18.93101},
                {"lon": 72.83339, "lat": 18.93139},
                {"lon": 72.83301, "lat": 18.93139},
                {"lon": 72.83301, "lat": 18.93101},
            ],
        },
        # Separate OSM building -> should be kept alongside Overture
        {
            "type": "way",
            "id": 1002,
            "tags": {"building": "commercial", "building:levels": "4"},
            "geometry": [
                {"lon": 72.8345, "lat": 18.9308},
                {"lon": 72.8348, "lat": 18.9308},
                {"lon": 72.8348, "lat": 18.9311},
                {"lon": 72.8345, "lat": 18.9311},
                {"lon": 72.8345, "lat": 18.9308},
            ],
        },
    ]
    ov_buildings = [
        {
            "id": "ov-bldg-1",
            "name": None,
            "height": 22.5,
            "num_floors": 6,
            "subtype": "civic",
            "building_class": None,
            "roof_shape": "gabled",
            "roof_height": 3.2,
            "has_parts": True,
            "sources": [{"dataset": "osm", "confidence": 0.95}],
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[72.8330, 18.9310], [72.8334, 18.9310], [72.8334, 18.9314], [72.8330, 18.9314], [72.8330, 18.9310]]],
            },
        },
        {
            "id": "ov-bldg-missing-h",
            "name": "Unnamed Shed",
            "height": None,
            "num_floors": None,
            "subtype": "outbuilding",
            "building_class": None,
            "roof_shape": None,
            "has_parts": False,
            "sources": [{"dataset": "msft", "confidence": 0.8}],
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[72.8340, 18.9320], [72.8343, 18.9320], [72.8343, 18.9323], [72.8340, 18.9323], [72.8340, 18.9320]]],
            },
        },
    ]

    dataset = build_unified_dataset(
        aoi_bbox=bbox,
        normalized_crs="EPSG:32643",
        osm_elements=osm_elements,
        retrieved_at="2026-12-28T00:00:00Z",
        overture_buildings=ov_buildings,
        overture_building_parts=[],
        overture_release="2026-12-16.0",
        overture_retrieved_at="2026-12-28T00:00:00Z",
    )

    assert dataset.validation_stats.overture_buildings_count == 2
    assert dataset.validation_stats.osm_buildings_count == 2
    assert dataset.validation_stats.deduplicated_buildings_count == 1
    assert dataset.validation_stats.buildings_count == 3
    assert dataset.validation_stats.buildings_with_known_heights == 1
    assert dataset.validation_stats.buildings_with_estimated_heights == 1
    assert dataset.validation_stats.buildings_missing_heights == 1

    feats = {f["properties"].get("overture_id") or f["properties"]["osm_id"]: f["properties"] for f in dataset.buildings["features"]}
    merged = feats["ov-bldg-1"]
    assert merged["name"] == "OSM Masjid"
    assert merged["amenity"] == "place_of_worship"
    assert merged["height_m"] == 22.5
    assert merged["height_source"] == "source_verified"
    assert merged["provenance"]["source_provider"] == "overture_maps+osm_overpass"

    missing_h = feats["ov-bldg-missing-h"]
    assert missing_h["height_m"] is None
    assert missing_h["height_source"] == "missing"


def test_building_generator_overture_roof_shapes_and_parts() -> None:
    bbox = [72.8325, 18.9305, 72.8350, 18.9330]
    coord = CoordinateService(bbox, projected_crs="EPSG:32643")
    mats = MaterialService()
    terrain = generate_terrain_surface(coord, mats, None, grid_resolution=8)

    features = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[72.8330, 18.9310], [72.8334, 18.9310], [72.8334, 18.9314], [72.8330, 18.9314], [72.8330, 18.9310]]],
            },
            "properties": {
                "osm_id": "overture/ov-bldg-1",
                "name": "Gabled Part Building",
                "height_m": 18.0,
                "height_source": "source_verified",
                "roof_shape": "gabled",
                "roof_height": 3.0,
                "parts": [
                    {
                        "id": "p1",
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [[[72.8330, 18.9310], [72.8334, 18.9310], [72.8334, 18.9314], [72.8330, 18.9314], [72.8330, 18.9310]]],
                        },
                        "height_m": 12.0,
                        "min_height_m": 0.0,
                        "roof_shape": "hipped",
                    },
                    {
                        "id": "p2",
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [[[72.8331, 18.9311], [72.8333, 18.9311], [72.8333, 18.9313], [72.8331, 18.9313], [72.8331, 18.9311]]],
                        },
                        "height_m": 24.0,
                        "min_height_m": 12.0,
                        "roof_shape": "pyramidal",
                    },
                ],
            },
        }
    ]
    meshes, res = generate_buildings(features, coord, terrain, mats)
    assert res.buildings_generated == 1
    assert res.source_verified_heights == 1
    # 2 parts * (walls + roof) = 4 meshes
    assert len(meshes) == 4


def test_worker_overture_failure_falls_back_to_osm() -> None:
    class _FakeOSM(OSMProvider):
        def fetch_area_features(self, bbox: list[float]) -> OSMRawResult:
            return OSMRawResult(
                bbox=bbox,
                cached=False,
                retrieved_at="2026-12-28T00:00:00Z",
                elements=[
                    {
                        "type": "way",
                        "id": 999,
                        "tags": {"building": "yes", "height": "14"},
                        "geometry": [
                            {"lon": 72.8330, "lat": 18.9310},
                            {"lon": 72.8333, "lat": 18.9310},
                            {"lon": 72.8333, "lat": 18.9313},
                            {"lon": 72.8330, "lat": 18.9313},
                            {"lon": 72.8330, "lat": 18.9310},
                        ],
                    }
                ],
            )

    class _FailingOverture(OvertureProvider):
        def fetch_area_buildings(self, bbox: list[float]) -> OvertureRawResult:
            raise OvertureError("Simulated S3 timeout")

    class _FakeElev(ElevationProvider):
        def acquire_terrain(self, bbox: list[float]) -> TerrainMetadata:
            return TerrainMetadata(
                source_name="Flat",
                status="unavailable",
                licence="N/A",
                acquisition_date="2026-12-28",
                coverage_bbox=bbox,
                detail="test",
            )

    class _FakeRepo:
        def persist_dataset(self, **kwargs: Any) -> int:
            return 1

    settings = Settings(redis_url="redis://127.0.0.1:63999/0")
    store = JobStore(settings)
    payload = JobCreateRequest(
        project_name="Fallback Test",
        mode="without_resources",
        without_resources=WithoutResourcesInput(
            query="Horniman Circle",
            confirmed=True,
            bbox=[72.8325, 18.9305, 72.8350, 18.9330],
        ),
    )
    job = store.create_job(payload)
    asyncio.run(
        execute_generation_job(
            store,
            job.id,
            payload,
            step_delay=0.0,
            settings=settings,
            osm_provider=_FakeOSM(),
            overture_provider=_FailingOverture(),
            elevation_provider=_FakeElev(),
            postgis_repo=_FakeRepo(),
        )
    )
    done = store.get_job(job.id)
    assert done is not None
    assert done.status == "completed"
    assert done.quality_report is not None
    assert done.quality_report.buildings_detected == 1
    assert any("falling back to OSM-only buildings" in log.message for log in done.logs)

"""Mocked end-to-end Phase 2 background job & PostGIS persistence tests."""

import asyncio
from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.schemas.job import JobCreateRequest, WithoutResourcesInput
from app.services.job_store import JobStore
from app.services.postgis_repository import PostGISPersistenceError, PostGISRepository
from app.services.providers.elevation import TerrainMetadata
from app.services.providers.overpass import OSMRawResult
from app.services.worker import execute_generation_job


def _sample_osm_result() -> OSMRawResult:
    return OSMRawResult(
        bbox=[72.832, 18.931, 72.834, 18.933],
        cached=False,
        retrieved_at="2026-12-21T00:00:00Z",
        elements=[
            {
                "type": "way",
                "id": 501,
                "tags": {"building": "yes", "building:levels": "4"},
                "geometry": [
                    {"lat": 18.9315, "lon": 72.8325},
                    {"lat": 18.9315, "lon": 72.8328},
                    {"lat": 18.9318, "lon": 72.8328},
                    {"lat": 18.9318, "lon": 72.8325},
                ],
            },
            {
                "type": "way",
                "id": 601,
                "tags": {"highway": "residential", "name": "Oak Rd"},
                "geometry": [
                    {"lat": 18.9312, "lon": 72.8322},
                    {"lat": 18.9322, "lon": 72.8322},
                ],
            },
        ],
    )


def test_phase2_job_completes_when_all_mandatory_stages_succeed() -> None:
    store = JobStore()
    req = JobCreateRequest(
        project_name="Horniman Test",
        mode="without_resources",
        without_resources=WithoutResourcesInput(
            query="Horniman Circle",
            display_name="Horniman Circle, Mumbai",
            bbox=[72.832, 18.931, 72.834, 18.933],
            confirmed=True,
        ),
    )
    job = store.create_job(req)

    mock_osm = MagicMock()
    mock_osm.fetch_area_features.return_value = _sample_osm_result()

    mock_elev = MagicMock()
    mock_elev.acquire_terrain.return_value = TerrainMetadata(
        source_name="Copernicus DEM GLO-90",
        licence="Copernicus",
        resolution_m=90.0,
        acquisition_date="2026-12-21T00:00:00Z",
        coverage_bbox=[72.832, 18.931, 72.834, 18.933],
        min_elevation_m=5.0,
        max_elevation_m=12.0,
        mean_elevation_m=8.5,
        sample_count=25,
        status="available",
        detail="ok",
    )

    mock_repo = MagicMock(spec=PostGISRepository)
    mock_repo.persist_dataset.return_value = 2

    asyncio.run(
        execute_generation_job(
            store,
            job.id,
            req,
            step_delay=0.0,
            settings=Settings(overture_enabled=False),
            osm_provider=mock_osm,
            elevation_provider=mock_elev,
            postgis_repo=mock_repo,
        )
    )

    final_job = store.get_job(job.id)
    assert final_job is not None
    assert final_job.status == "completed"
    assert final_job.quality_report is not None
    assert final_job.quality_report.buildings_detected == 1
    assert final_job.quality_report.buildings_with_estimated_heights == 1
    assert store.get_dataset(job.id) is not None
    mock_repo.persist_dataset.assert_called_once()


def test_phase2_job_fails_if_postgis_persistence_fails() -> None:
    store = JobStore()
    req = JobCreateRequest(
        project_name="DB Failure Test",
        mode="without_resources",
        without_resources=WithoutResourcesInput(
            query="Horniman Circle",
            bbox=[72.832, 18.931, 72.834, 18.933],
            confirmed=True,
        ),
    )
    job = store.create_job(req)

    mock_osm = MagicMock()
    mock_osm.fetch_area_features.return_value = _sample_osm_result()
    mock_elev = MagicMock()
    mock_elev.acquire_terrain.return_value = TerrainMetadata(
        source_name="Copernicus DEM GLO-90",
        licence="Copernicus",
        acquisition_date="2026-12-21T00:00:00Z",
        coverage_bbox=[72.832, 18.931, 72.834, 18.933],
        status="unavailable",
        detail="unavailable",
    )
    mock_repo = MagicMock(spec=PostGISRepository)
    mock_repo.persist_dataset.side_effect = PostGISPersistenceError("Connection refused")

    asyncio.run(
        execute_generation_job(
            store,
            job.id,
            req,
            step_delay=0.0,
            settings=Settings(overture_enabled=False),
            osm_provider=mock_osm,
            elevation_provider=mock_elev,
            postgis_repo=mock_repo,
        )
    )

    final_job = store.get_job(job.id)
    assert final_job is not None
    assert final_job.status == "failed"
    assert "Connection refused" in (final_job.error_message or "")


def test_postgis_repository_executes_spatial_inserts() -> None:
    from app.services.unified_geo import build_unified_dataset

    ds = build_unified_dataset(
        aoi_bbox=[72.832, 18.931, 72.834, 18.933],
        normalized_crs="EPSG:32643",
        osm_elements=_sample_osm_result().elements,
        retrieved_at="2026-12-21T00:00:00Z",
    )
    mock_conn = MagicMock()
    mock_engine = MagicMock()
    mock_engine.begin.return_value.__enter__.return_value = mock_conn

    with patch("app.services.postgis_repository.create_engine", return_value=mock_engine):
        repo = PostGISRepository(Settings())
        count = repo.persist_dataset(
            project_id="00000000-0000-0000-0000-000000000001",
            project_name="Test",
            mode="without_resources",
            location_label="Mumbai",
            job_id="00000000-0000-0000-0000-000000000002",
            dataset=ds,
        )
    assert count == 2
    assert mock_conn.execute.call_count >= 8

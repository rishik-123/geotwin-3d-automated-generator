"""Phase 7 Persistence, Retry, Recovery, Logs, and Project Management tests."""

import os
from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.main import app
from app.schemas.job import JobCreateRequest, ProcessingLogEntry, QualityReport, WithResourcesInput
from app.services.job_store import JobStore, MAX_JOB_RETRIES, job_store, utc_now


def test_phase7_project_search_filter_update_logs_and_report_export() -> None:
    job_store.clear()
    client = TestClient(app)

    # Create 2 jobs (one with_resources, one simulated failure)
    r1 = client.post(
        "/api/v1/jobs",
        json={
            "project_name": "Marine Drive Heritage",
            "mode": "with_resources",
            "with_resources": {"geojson_filename": "area.geojson", "geojson_feature_count": 5, "image_filenames": []},
        },
    )
    assert r1.status_code == 202
    j1 = r1.json()

    r2 = client.post(
        "/api/v1/jobs",
        json={
            "project_name": "Andheri Fail Test",
            "mode": "with_resources",
            "simulate_failure": True,
        },
    )
    assert r2.status_code == 202
    j2 = r2.json()

    # Search & filter projects
    p_search = client.get("/api/v1/projects?q=Marine")
    assert p_search.status_code == 200
    assert len(p_search.json()) == 1
    assert p_search.json()[0]["name"] == "Marine Drive Heritage"

    # Update project metadata
    upd = client.patch(
        f"/api/v1/projects/{j1['project_id']}",
        json={"name": "Marine Drive Heritage v2", "location_label": "South Mumbai"},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Marine Drive Heritage v2"

    # Overview endpoint
    ov = client.get("/api/v1/projects/overview")
    assert ov.status_code == 200
    assert ov.json()["total_projects"] == 2

    # Filtered logs
    err_logs = client.get(f"/api/v1/jobs/{j2['id']}/logs?level=error")
    assert err_logs.status_code == 200
    assert len(err_logs.json()) >= 1

    # Export JSON quality report
    exp = client.get(f"/api/v1/jobs/{j1['id']}/report/export")
    assert exp.status_code == 200
    assert exp.json()["quality_report"]["buildings_detected"] == 0

    # Retrying a completed job returns 400
    bad_retry = client.post(f"/api/v1/jobs/{j1['id']}/retry")
    assert bad_retry.status_code == 400

    # Retry failed job works and increments retry_count
    ok_retry = client.post(f"/api/v1/jobs/{j2['id']}/retry")
    assert ok_retry.status_code == 202
    assert ok_retry.json()["retry_count"] == 1


def test_phase7_max_retry_limit_enforced() -> None:
    store = JobStore(auto_hydrate=False)
    store.clear()
    job = store.create_job(
        JobCreateRequest(
            project_name="Retry Cap Test",
            mode="with_resources",
            with_resources=WithResourcesInput(image_filenames=[]),
            simulate_failure=True,
        )
    )
    for _ in range(MAX_JOB_RETRIES):
        store.update_job(job.id, status="failed", error_message="err")
        res = store.prepare_retry(job.id)
        assert res is not None

    store.update_job(job.id, status="failed", error_message="err")
    with pytest.raises(ValueError, match="Maximum retry limit"):
        store.prepare_retry(job.id)


@pytest.mark.skipif(
    os.getenv("GEOTWIN_RUN_REAL_PHASE7_TESTS") != "1",
    reason="Set GEOTWIN_RUN_REAL_PHASE7_TESTS=1 to run real PostgreSQL + Redis + RustFS restart persistence test",
)
def test_real_postgresql_restart_recovery_and_persistence() -> None:
    get_settings.cache_clear()
    settings = get_settings()

    # 1. Boot first JobStore instance backed by real PostgreSQL + Redis + RustFS
    store_before = JobStore(settings=settings, auto_hydrate=True)

    # Create a completed job with QualityReport and an interrupted "running" job
    completed_job = store_before.create_job(
        JobCreateRequest(
            project_name="Phase 7 Persist Verified Twin",
            mode="with_resources",
            with_resources=WithResourcesInput(image_filenames=[]),
        )
    )
    
    store_before.update_job(
        completed_job.id,
        status="completed",
        current_stage="Completed",
        progress_percent=100,
        quality_report=QualityReport(
            buildings_detected=12,
            buildings_with_known_heights=4,
            buildings_with_estimated_heights=8,
            road_coverage="5 roads",
            terrain_source_and_resolution="Flat-Ground Fallback",
            image_source_coverage="None",
            overall_quality_category="Phase 7 Persistence Test",
        ),
        completed=True,
    )

    interrupted_job = store_before.create_job(
        JobCreateRequest(
            project_name="Phase 7 Crash Recovery Twin",
            mode="with_resources",
            with_resources=WithResourcesInput(image_filenames=[]),
        )
    )
    store_before.update_job(
        interrupted_job.id,
        status="running",
        current_stage="Stage 3: Building Data Acquisition",
        progress_percent=42,
        log_entry=ProcessingLogEntry(
            timestamp=utc_now(),
            stage="acquisition",
            level="info",
            message="Simulated mid-flight running state before restart.",
        ),
    )

    # 2. Simulate full backend restart with a brand-new JobStore hydrating from PostgreSQL
    store_after = JobStore(settings=settings, auto_hydrate=True)

    persisted_done = store_after.get_job(completed_job.id)
    assert persisted_done is not None
    assert persisted_done.status == "completed"
    assert persisted_done.quality_report is not None
    assert persisted_done.quality_report.buildings_detected == 12

    recovered_job = store_after.get_job(interrupted_job.id)
    assert recovered_job is not None
    assert recovered_job.status == "failed"
    assert "restart" in (recovered_job.error_message or "").lower()
    assert any(l.stage == "recovery" for l in recovered_job.logs)

    # Safe retry after restart does not create duplicate project
    proj_count_before = len(store_after.list_projects())
    retry_res = store_after.prepare_retry(interrupted_job.id)
    assert retry_res is not None
    assert retry_res[0].retry_count == 1
    assert len(store_after.list_projects()) == proj_count_before

"""Generation job and project endpoint tests."""

import time
from fastapi.testclient import TestClient


def test_create_with_resources_job_lifecycle(client: TestClient) -> None:
    payload = {
        "project_name": "Test Campus Twin",
        "mode": "with_resources",
        "with_resources": {
            "geojson_filename": "buildings.geojson",
            "geojson_feature_count": 12,
            "pdf_filename": "site_plan.pdf",
            "image_filenames": ["facade_01.jpg"],
        },
    }
    create_res = client.post("/api/v1/jobs", json=payload)
    assert create_res.status_code == 202
    created = create_res.json()
    assert created["status"] == "queued"
    assert created["pipeline_implemented"] is False
    assert created["model_url"] is None

    # TestClient runs BackgroundTasks synchronously before returning or shortly after;
    # poll briefly to verify completed state and honest quality report.
    job_id = created["id"]
    final_data = None
    for _ in range(20):
        res = client.get(f"/api/v1/jobs/{job_id}")
        assert res.status_code == 200
        final_data = res.json()
        if final_data["status"] == "completed":
            break
        time.sleep(0.05)

    assert final_data is not None
    assert final_data["status"] == "completed"
    assert final_data["progress_percent"] == 100
    assert final_data["model_url"] is None
    assert final_data["quality_report"]["overall_quality_category"] == "Mode A Validated"
    assert len(final_data["logs"]) >= 2

    projects_res = client.get("/api/v1/projects")
    assert projects_res.status_code == 200
    assert len(projects_res.json()) == 1


def test_create_without_resources_job_requires_confirmation(client: TestClient) -> None:
    payload = {
        "project_name": "Unconfirmed Area Twin",
        "mode": "without_resources",
        "without_resources": {
            "query": "Mumbai Fort",
            "confirmed": False,
        },
    }
    create_res = client.post("/api/v1/jobs", json=payload)
    assert create_res.status_code == 202
    job_id = create_res.json()["id"]

    res = client.get(f"/api/v1/jobs/{job_id}")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "failed"
    assert "confirmation" in data["error_message"].lower()


def test_simulated_failure_transitions_to_failed(client: TestClient) -> None:
    payload = {
        "project_name": "Failure Test Twin",
        "mode": "without_resources",
        "without_resources": {
            "query": "Bandra West",
            "bbox": [72.82, 19.05, 72.84, 19.07],
            "confirmed": True,
        },
        "simulate_failure": True,
    }
    create_res = client.post("/api/v1/jobs", json=payload)
    assert create_res.status_code == 202
    job_id = create_res.json()["id"]

    res = client.get(f"/api/v1/jobs/{job_id}")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "failed"
    assert data["error_message"] is not None


def test_missing_job_returns_404(client: TestClient) -> None:
    res = client.get("/api/v1/jobs/nonexistent-id")
    assert res.status_code == 404

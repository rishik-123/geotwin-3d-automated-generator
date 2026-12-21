"""Automated tests for Phase 4 Resource-Based Digital Twin Generation."""

import io
import json
import time
from pathlib import Path

import fitz
from fastapi.testclient import TestClient
from PIL import Image

from app.schemas.resource import ControlPointPair
from app.services.resources.feature_matching_service import match_and_merge_layer
from app.services.resources.geojson_processor import process_geojson_bytes
from app.services.resources.georeferencing_service import georeference_pdf_features
from app.services.resources.image_processor import process_image_bytes
from app.services.resources.pdf_processor import process_pdf_bytes
from app.services.resources.resource_integration_service import resource_service


def _sample_geojson_bytes() -> bytes:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [72.8322, 18.9312],
                            [72.8326, 18.9312],
                            [72.8326, 18.9316],
                            [72.8322, 18.9316],
                            [72.8322, 18.9312],
                        ]
                    ],
                },
                "properties": {"id": "b1", "name": "Resource Tower", "height": "22 m"},
            },
            # Duplicate of b1
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [72.8322, 18.9312],
                            [72.8326, 18.9312],
                            [72.8326, 18.9316],
                            [72.8322, 18.9316],
                            [72.8322, 18.9312],
                        ]
                    ],
                },
                "properties": {"id": "b1_dup"},
            },
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[72.8320, 18.9310], [72.8330, 18.9310]],
                },
                "properties": {"id": "r1", "highway": "primary", "name": "Main Ave"},
            },
            # Landuse zone -> must NOT be treated as a building
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[72.8320, 18.9310], [72.8330, 18.9310], [72.8330, 18.9320], [72.8320, 18.9320], [72.8320, 18.9310]]],
                },
                "properties": {"id": "lu1", "landuse": "residential", "name": "Test Colony"},
            },
            # Point POI -> extracted into pois
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [72.8325, 18.9315]},
                "properties": {"id": "p1", "amenity": "hospital", "name": "City Clinic"},
            },
            # Unsupported GeometryCollection -> reported
            {
                "type": "Feature",
                "geometry": {"type": "GeometryCollection", "geometries": []},
                "properties": {"id": "gc1"},
            },
        ],
    }
    return json.dumps(payload).encode("utf-8")


def _sample_pdf_bytes(*, scanned_only: bool = False) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    if not scanned_only:
        # Draw a building rectangle and a road line + labels
        page.draw_rect(fitz.Rect(80, 80, 160, 160), color=(0, 0, 0), width=1.5)
        page.draw_line(fitz.Point(40, 300), fitz.Point(360, 300), color=(0, 0, 0), width=2)
        page.insert_text((85, 120), "Main Hospital")
        page.insert_text((20, 30), "Scale 1:500 North")
    data = doc.tobytes()
    doc.close()
    return data


def _sample_png_bytes() -> bytes:
    img = Image.new("RGB", (120, 80), color=(180, 140, 100))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_geojson_processor_validation_dedup_and_crs() -> None:
    res = process_geojson_bytes(_sample_geojson_bytes(), "campus.geojson")
    assert len(res.buildings) == 1
    assert len(res.roads) == 1
    assert len(res.pois) >= 1
    assert res.duplicate_count == 1
    assert len(res.unsupported_or_invalid) == 1
    assert res.bbox is not None


def test_pdf_vector_text_and_ocr_fallback() -> None:
    pdf_res = process_pdf_bytes(_sample_pdf_bytes(scanned_only=False), "site_plan.pdf")
    assert pdf_res.page_count == 1
    assert pdf_res.detected_scale == "1:500"
    assert pdf_res.north_indicator_found is True
    assert len(pdf_res.pages[0].polygons) >= 1
    assert len(pdf_res.pages[0].lines) >= 1

    # Scanned-only page triggers OCR fallback cleanly even if Tesseract binary is absent
    scanned_res = process_pdf_bytes(_sample_pdf_bytes(scanned_only=True), "scanned.pdf")
    assert scanned_res.pages[0].is_scanned_candidate is True
    assert len(scanned_res.notes) >= 1


def test_georeferencing_with_control_points() -> None:
    pdf_res = process_pdf_bytes(_sample_pdf_bytes(), "site_plan.pdf")
    cps = [
        ControlPointPair(pdf_x=0, pdf_y=0, lon=72.8320, lat=18.9330),
        ControlPointPair(pdf_x=400, pdf_y=0, lon=72.8340, lat=18.9330),
        ControlPointPair(pdf_x=400, pdf_y=400, lon=72.8340, lat=18.9310),
        ControlPointPair(pdf_x=0, pdf_y=400, lon=72.8320, lat=18.9310),
    ]
    buildings, roads, info = georeference_pdf_features(
        polygons=pdf_res.pages[0].polygons,
        lines=pdf_res.pages[0].lines,
        page_width_pt=400,
        page_height_pt=400,
        control_points=cps,
    )
    assert info.status == "georeferenced"
    assert info.method == "affine_control_points"
    assert info.rmse_meters is not None and info.rmse_meters < 1.0
    assert len(buildings) >= 1
    assert len(roads) >= 1


def test_image_processor_and_feature_matching() -> None:
    img_res = process_image_bytes(_sample_png_bytes(), "facade.png")
    assert img_res.width_px == 120
    assert img_res.height_px == 80
    assert img_res.placement_status == "unplaced_reference_only"
    assert img_res.dominant_rgb == [180, 140, 100]

    # Overlapping feature conflict detection
    primary = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[72.8320, 18.9310], [72.8325, 18.9310], [72.8325, 18.9315], [72.8320, 18.9315], [72.8320, 18.9310]]],
            },
            "properties": {"name": "GeoJSON Bldg"},
        }
    ]
    secondary = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[72.8321, 18.9311], [72.8326, 18.9311], [72.8326, 18.9315], [72.8321, 18.9315], [72.8321, 18.9311]]],
            },
            "properties": {"name": "PDF Bldg"},
        }
    ]
    merged, conflicts, _ = match_and_merge_layer(
        layer_name="building",
        primary_features=primary,
        secondary_features=secondary,
        primary_label="user_geojson",
        secondary_label="user_pdf",
    )
    assert len(conflicts) == 1
    assert len(merged) == 1


def test_end_to_end_mode_a_resources_to_glb(client: TestClient) -> None:
    from unittest.mock import patch
    from app.core.config import get_settings

    resource_service.clear()
    # Use local fallback in mocked API unit test so it runs offline even without RustFS
    test_cfg = get_settings().model_copy(
        update={"storage_primary_backend": "local", "storage_allow_local_fallback": True}
    )
    client.app.dependency_overrides[get_settings] = lambda: test_cfg
    try:
        with patch("app.services.worker.get_settings", return_value=test_cfg):
            _run_mode_a_e2e_assertions(client)
    finally:
        client.app.dependency_overrides.pop(get_settings, None)


def _run_mode_a_e2e_assertions(client: TestClient) -> None:

    # 1. Create session
    s_res = client.post("/api/v1/resources/sessions", json={"project_name": "E2E Mode A Twin"})
    assert s_res.status_code == 201
    sid = s_res.json()["id"]

    # 2. Reject unsupported file type
    bad_up = client.post(
        f"/api/v1/resources/sessions/{sid}/upload",
        files=[("files", ("script.exe", b"mz", "application/octet-stream"))],
    )
    assert bad_up.status_code == 400

    # 3. Upload GeoJSON + PDF + PNG
    up_res = client.post(
        f"/api/v1/resources/sessions/{sid}/upload",
        files=[
            ("files", ("campus.geojson", _sample_geojson_bytes(), "application/geo+json")),
            ("files", ("plan.pdf", _sample_pdf_bytes(), "application/pdf")),
            ("files", ("photo.png", _sample_png_bytes(), "image/png")),
        ],
    )
    assert up_res.status_code == 200
    assert len(up_res.json()) == 3

    # 4. Process resources
    proc_res = client.post(f"/api/v1/resources/sessions/{sid}/process", json={})
    assert proc_res.status_code == 200
    proc_data = proc_res.json()
    assert proc_data["report"]["successfully_processed"] == 3
    assert proc_data["georeferencing"]["status"] == "georeferenced"

    # 5. Integrate after admin confirmation
    int_res = client.post(
        f"/api/v1/resources/sessions/{sid}/integrate",
        json={"confirmed": True, "conflict_resolutions": {}},
    )
    assert int_res.status_code == 200
    assert int_res.json()["integrated_job_id"] is not None

    # 6. Trigger Phase 3 3D generation and verify valid GLB binary
    gen_res = client.post(f"/api/v1/resources/sessions/{sid}/generate-3d")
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
    model_res = client.get(f"/api/v1/jobs/{gen_id}/model")
    assert model_res.status_code == 200
    assert model_res.content[:4] == b"glTF"

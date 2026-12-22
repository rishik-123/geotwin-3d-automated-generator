"""Phase 5 Advanced 3D Reconstruction tests (fixture/mocked + optional real USGS 3DEP LAZ & RustFS E2E)."""

import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import laspy
import numpy as np
import open3d as o3d
import pytest


from app.core.config import get_settings
from app.main import app
from app.schemas.reconstruction import ControlPointPair, ReconstructionConfig
from app.services.reconstruction.alignment_service import (
    compare_with_reference_geometry,
    compute_similarity_transform,
)

from app.services.reconstruction.lidar_processor import (
    PointCloudProcessingError,
    inspect_point_cloud_file,
    load_and_process_point_cloud,
)
from app.services.reconstruction.photogrammetry_service import (
    PhotogrammetryError,
    run_colmap_photogrammetry,
)
from app.services.reconstruction.reconstruction_service import reconstruction_service
from app.services.reconstruction.surface_reconstructor import reconstruct_surface_from_point_cloud
from app.services.storage_service import StorageService


def _make_sample_terrain_building_points(n_ground: int = 400, n_box: int = 200) -> np.ndarray:
    rng = np.random.default_rng(42)
    gx = rng.uniform(-10.0, 10.0, n_ground)
    gy = rng.uniform(-10.0, 10.0, n_ground)
    gz = 0.05 * np.sin(gx) + rng.normal(0.0, 0.02, n_ground)
    ground = np.column_stack((gx, gy, gz))

    bx = rng.uniform(-2.0, 2.0, n_box)
    by = rng.uniform(-2.0, 2.0, n_box)
    bz = rng.uniform(0.2, 5.0, n_box)
    box = np.column_stack((bx, by, bz))
    return np.vstack((ground, box))


def _write_fixture_las(path: Path, epsg: int | None = 32643) -> None:
    pts = _make_sample_terrain_building_points()
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.scales = np.array([0.001, 0.001, 0.001])
    header.offsets = np.array([726000.0, 2100000.0, 10.0])
    if epsg is not None:
        from pyproj import CRS

        header.add_crs(CRS.from_epsg(epsg))
    las = laspy.LasData(header)
    las.x = pts[:, 0] + 726000.0
    las.y = pts[:, 1] + 2100000.0
    las.z = pts[:, 2] + 10.0
    las.red = np.full(len(pts), 40000, dtype=np.uint16)
    las.green = np.full(len(pts), 30000, dtype=np.uint16)
    las.blue = np.full(len(pts), 20000, dtype=np.uint16)
    las.write(str(path))


def test_lidar_las_inspection_normalization_and_poisson_reconstruction(tmp_path: Path) -> None:
    las_path = tmp_path / "sample.las"
    _write_fixture_las(las_path, epsg=32643)

    meta = inspect_point_cloud_file(las_path)
    assert meta.format == "las"
    assert meta.point_count == 600
    assert meta.crs == "EPSG:32643"
    assert meta.has_rgb is True

    cfg = ReconstructionConfig(surface_method="poisson", poisson_depth=6, run_ground_segmentation=True)
    proc = load_and_process_point_cloud(las_path, cfg)
    assert proc.alignment_status == "georeferenced"
    assert proc.filtered_point_count > 100
    assert proc.classification_method == "open3d_ransac_ground_plane"
    assert "ground_plane_ransac" in proc.classification_stats

    surface = reconstruct_surface_from_point_cloud(proc.point_cloud, cfg)
    assert surface.vertex_count > 20
    assert surface.face_count > 20
    assert surface.has_vertex_colors is True


def test_unreferenced_ply_and_alpha_shape_reconstruction(tmp_path: Path) -> None:
    pts = _make_sample_terrain_building_points(200, 100)
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(pts)
    ply_path = tmp_path / "unreferenced.ply"
    o3d.io.write_point_cloud(str(ply_path), pcd)

    cfg = ReconstructionConfig(surface_method="alpha_shape", run_ground_segmentation=False)
    proc = load_and_process_point_cloud(ply_path, cfg)
    assert proc.alignment_status == "unreferenced_local"

    surface = reconstruct_surface_from_point_cloud(proc.point_cloud, cfg)
    assert surface.face_count > 10


def test_empty_or_invalid_point_cloud_raises(tmp_path: Path) -> None:
    bad_ply = tmp_path / "empty.ply"
    bad_ply.write_text("ply\nformat ascii 1.0\nelement vertex 0\nend_header\n", encoding="utf-8")
    with pytest.raises(PointCloudProcessingError):
        inspect_point_cloud_file(bad_ply)


def test_control_point_alignment_and_reference_comparison(tmp_path: Path) -> None:
    # Known 90-deg Z rotation + translation + scale=2.0
    src = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    dst = np.array([[10.0, 5.0, 1.0], [10.0, 7.0, 1.0], [8.0, 5.0, 1.0], [10.0, 5.0, 3.0]])
    cps = [ControlPointPair(source_xyz=s.tolist(), target_xyz=d.tolist()) for s, d in zip(src, dst)]

    T = compute_similarity_transform(cps, allow_scale=True)
    src_h = np.hstack((src, np.ones((len(src), 1))))
    transformed = (T @ src_h.T).T[:, :3]
    assert np.allclose(transformed, dst, atol=1e-6)

    # Reference geometry comparison
    pts = _make_sample_terrain_building_points(150, 50)
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(pts)
    ref_path = tmp_path / "ref.ply"
    o3d.io.write_point_cloud(str(ref_path), pcd)

    metrics = compare_with_reference_geometry(reconstructed_pcd=pcd, reference_path=ref_path, threshold_unit=0.1)
    assert metrics.mean_distance == 0.0
    assert metrics.chamfer_distance == 0.0
    assert metrics.coverage_ratio_within_threshold == 1.0


def test_photogrammetry_rejects_too_few_or_non_overlapping_images(tmp_path: Path) -> None:
    # < 3 images
    with pytest.raises(PhotogrammetryError, match="at least 3"):
        run_colmap_photogrammetry(
            image_paths=[tmp_path / "a.jpg"],
            workspace_dir=tmp_path / "ws1",
            config=ReconstructionConfig(),
        )

    # 3 blank/featureless images -> COLMAP must fail cleanly instead of fabricating
    import cv2

    imgs = []
    for i in range(3):
        p = tmp_path / f"blank_{i}.jpg"
        cv2.imwrite(str(p), np.full((240, 320, 3), 128 + i * 10, dtype=np.uint8))
        imgs.append(p)

    with pytest.raises(PhotogrammetryError):
        run_colmap_photogrammetry(
            image_paths=imgs,
            workspace_dir=tmp_path / "ws2",
            config=ReconstructionConfig(),
        )


def test_phase5_api_lidar_and_reference_e2e_mocked_storage(tmp_path: Path) -> None:
    reconstruction_service.clear()
    test_cfg = get_settings().model_copy(
        update={"storage_primary_backend": "local", "storage_allow_local_fallback": True, "local_temp_dir": str(tmp_path / "tmp")}
    )
    las_path = tmp_path / "campus.las"
    _write_fixture_las(las_path, epsg=32643)

    ref_pcd = o3d.geometry.PointCloud()
    ref_pcd.points = o3d.utility.Vector3dVector(_make_sample_terrain_building_points(100, 50))
    ref_path = tmp_path / "truth.ply"
    o3d.io.write_point_cloud(str(ref_path), ref_pcd)

    client = TestClient(app)
    app.dependency_overrides[get_settings] = lambda: test_cfg
    try:
        s_res = client.post(
            "/api/v1/reconstruction/sessions",
            json={"project_name": "Fixture LiDAR Twin", "mode": "lidar"},
        )
        assert s_res.status_code == 201
        sid = s_res.json()["id"]

        up1 = client.post(
            f"/api/v1/reconstruction/sessions/{sid}/upload",
            data={"role": "point_cloud"},
            files=[("files", ("campus.las", las_path.read_bytes(), "application/octet-stream"))],
        )
        assert up1.status_code == 200, up1.text
        assert up1.json()[0]["metadata"]["point_count"] == 600

        up2 = client.post(
            f"/api/v1/reconstruction/sessions/{sid}/upload",
            data={"role": "reference_geometry"},
            files=[("files", ("truth.ply", ref_path.read_bytes(), "application/octet-stream"))],
        )
        assert up2.status_code == 200

        run_res = client.post(
            f"/api/v1/reconstruction/sessions/{sid}/run",
            json={"surface_method": "poisson", "poisson_depth": 6},
        )
        assert run_res.status_code == 202

        status_res = client.get(f"/api/v1/reconstruction/sessions/{sid}")
        assert status_res.status_code == 200
        body = status_res.json()
        assert body["status"] == "completed", body.get("error_message")
        assert body["quality_report"]["imported_point_count"] == 600
        assert body["quality_report"]["reconstructed_face_count"] > 20
        assert body["quality_report"]["reference_comparison"] is not None

        glb_res = client.get(f"/api/v1/reconstruction/sessions/{sid}/model")
        assert glb_res.status_code == 200
        assert glb_res.content[:4] == b"glTF"
    finally:
        app.dependency_overrides.pop(get_settings, None)


@pytest.mark.skipif(
    os.getenv("GEOTWIN_RUN_REAL_PHASE5_TESTS") != "1",
    reason="Set GEOTWIN_RUN_REAL_PHASE5_TESTS=1 to run real USGS 3DEP LAZ + RustFS E2E test",
)
def test_real_usgs_3dep_laz_reconstruction_on_rustfs() -> None:
    import httpx

    reconstruction_service.clear()
    get_settings.cache_clear()
    settings = get_settings()
    storage = StorageService(settings)

    # Fetch small real public USGS 3DEP LAZ tile (Calhoun County, TX EPT root tile ~212 KB)
    usgs_url = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/ARRA-TX_CalhounCo_2010/ept-data/0-0-0-0.laz"
    resp = httpx.get(usgs_url, timeout=30.0)
    assert resp.status_code == 200
    laz_bytes = resp.content
    assert len(laz_bytes) > 50_000

    # Store raw public dataset in RustFS (not in local project folder)
    ds_obj = storage.upload_bytes(
        object_key="datasets/usgs-3dep/ARRA-TX_CalhounCo_2010_0-0-0-0.laz",
        data=laz_bytes,
        content_type="application/octet-stream",
    )
    assert ds_obj.storage_backend == "rustfs"

    client = TestClient(app)
    s_res = client.post(
        "/api/v1/reconstruction/sessions",
        json={"project_name": "USGS 3DEP CalhounCo LAZ", "mode": "lidar"},
    )
    assert s_res.status_code == 201
    sid = s_res.json()["id"]

    up_res = client.post(
        f"/api/v1/reconstruction/sessions/{sid}/upload",
        data={"role": "point_cloud"},
        files=[("files", ("0-0-0-0.laz", laz_bytes, "application/octet-stream"))],
    )
    assert up_res.status_code == 200, up_res.text
    assert up_res.json()[0]["storage_backend"] == "rustfs"

    run_res = client.post(
        f"/api/v1/reconstruction/sessions/{sid}/run",
        json={"surface_method": "poisson", "poisson_depth": 7, "voxel_size": 0.0},
    )
    assert run_res.status_code == 202

    st = client.get(f"/api/v1/reconstruction/sessions/{sid}").json()
    assert st["status"] == "completed", st.get("error_message")
    report = st["quality_report"]
    print("REAL USGS REPORT:", report)
    assert report["imported_point_count"] > 1000
    assert report["reconstructed_vertex_count"] > 100
    assert report["reconstructed_face_count"] > 100
    assert st["glb_bucket"] == settings.s3_bucket_name

    glb_res = client.get(f"/api/v1/reconstruction/sessions/{sid}/model")
    assert glb_res.status_code == 200
    assert glb_res.content[:4] == b"glTF"


@pytest.mark.skipif(
    os.getenv("GEOTWIN_RUN_REAL_PHASE5_TESTS") != "1",
    reason="Set GEOTWIN_RUN_REAL_PHASE5_TESTS=1 to run real pycolmap + RustFS E2E test",
)
def test_real_photogrammetry_colmap_to_glb_on_rustfs() -> None:
    import cv2

    reconstruction_service.clear()
    get_settings.cache_clear()
    settings = get_settings()

    # Build two rich SIFT-textured 3D planar facades at different depths/angles and warp continuously
    rng = np.random.default_rng(7)
    textures = []
    for _ in range(2):
        tex = rng.integers(30, 225, (480, 640, 3), dtype=np.uint8)
        for _ in range(160):
            cx, cy = int(rng.integers(25, 615)), int(rng.integers(25, 455))
            r = int(rng.integers(8, 28))
            col = tuple(int(c) for c in rng.integers(0, 255, 3))
            cv2.circle(tex, (cx, cy), r, col, -1)
            cv2.rectangle(tex, (cx - r, cy - r), (cx + r, cy + r), (255 - col[0], 255 - col[1], 255 - col[2]), 2)
        textures.append(tex)

    # Define two 3D quads in world space (front facade at Z=4.0, angled wing at Z=3.3..4.0)
    quads_3d = [
        np.array([[-1.4, -1.0, 4.0], [0.4, -1.0, 4.0], [0.4, 1.0, 4.0], [-1.4, 1.0, 4.0]], dtype=np.float64),
        np.array([[0.3, -0.9, 3.9], [1.4, -0.9, 3.2], [1.4, 0.9, 3.2], [0.3, 0.9, 3.9]], dtype=np.float64),
    ]
    src_corners = np.array([[0.0, 0.0], [639.0, 0.0], [639.0, 479.0], [0.0, 479.0]], dtype=np.float32)

    K = np.array([[680.0, 0.0, 320.0], [0.0, 680.0, 240.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    target = np.array([0.0, 0.0, 3.7], dtype=np.float64)

    image_files: list[tuple[str, bytes]] = []
    for i in range(8):
        # Orbit camera smoothly around the 3D target with baseline parallax
        yaw = -0.28 + i * 0.08
        pitch = 0.05 * np.sin(i * 0.7)
        cam_pos = target + np.array([3.6 * np.sin(yaw), 0.25 * np.sin(i), -3.6 * np.cos(yaw)])
        forward = target - cam_pos
        forward /= np.linalg.norm(forward)
        up_approx = np.array([0.0, 1.0 + pitch * 0.2, 0.0])
        right = np.cross(up_approx, forward)
        right /= np.linalg.norm(right)
        up = np.cross(forward, right)
        R = np.vstack([right, up, forward])
        t = (-R @ cam_pos).reshape(3, 1)

        canvas = np.full((480, 640, 3), 24, dtype=np.uint8)
        for tex, quad in zip(textures, quads_3d):
            proj, _ = cv2.projectPoints(quad, R, t, K, None)
            dst_corners = proj.reshape(4, 2).astype(np.float32)
            H = cv2.getPerspectiveTransform(src_corners, dst_corners)
            warped = cv2.warpPerspective(tex, H, (640, 480), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
            mask_poly = np.zeros((480, 640), dtype=np.uint8)
            cv2.fillConvexPoly(mask_poly, np.round(dst_corners).astype(np.int32), 255)
            canvas[mask_poly > 0] = warped[mask_poly > 0]

        ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        assert ok
        image_files.append((f"view_{i:02d}.jpg", buf.tobytes()))

    client = TestClient(app)
    s_res = client.post(
        "/api/v1/reconstruction/sessions",
        json={"project_name": "COLMAP MultiView Photogrammetry", "mode": "photogrammetry"},
    )
    assert s_res.status_code == 201
    sid = s_res.json()["id"]

    up_res = client.post(
        f"/api/v1/reconstruction/sessions/{sid}/upload",
        data={"role": "image"},
        files=[("files", (name, data, "image/jpeg")) for name, data in image_files],
    )
    assert up_res.status_code == 200, up_res.text
    assert all(a["storage_backend"] == "rustfs" for a in up_res.json())

    run_res = client.post(
        f"/api/v1/reconstruction/sessions/{sid}/run",
        json={"surface_method": "poisson", "poisson_depth": 6, "matcher_type": "exhaustive"},
    ) 
    assert run_res.status_code == 202

    st = client.get(f"/api/v1/reconstruction/sessions/{sid}").json()
    assert st["status"] == "completed", st.get("error_message")
    report = st["quality_report"]
    print("REAL COLMAP REPORT:", report)
    assert report["input_image_count"] == 8
    assert report["registered_image_count"] >= 4
    assert report["imported_point_count"] >= 20
    assert report["reconstructed_face_count"] > 20
    assert st["glb_bucket"] == settings.s3_bucket_name


    glb_res = client.get(f"/api/v1/reconstruction/sessions/{sid}/model")
    assert glb_res.status_code == 200
    assert glb_res.content[:4] == b"glTF"

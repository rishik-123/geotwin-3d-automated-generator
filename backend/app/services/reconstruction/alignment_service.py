"""3D coordinate alignment (control points) and reference geometry validation."""

from pathlib import Path
from typing import Optional

import numpy as np
import open3d as o3d
import trimesh

from app.schemas.reconstruction import ControlPointPair, ReferenceComparisonMetrics


class AlignmentError(RuntimeError):
    """Raised when control point alignment or reference geometry comparison fails."""


def compute_similarity_transform(
    control_points: list[ControlPointPair],
    *,
    allow_scale: bool = True,
) -> np.ndarray:
    """
    Compute 4x4 rigid/similarity transform (Umeyama SVD) mapping source_xyz -> target_xyz.
    Requires at least 3 non-collinear control point pairs.
    """
    if len(control_points) < 3:
        raise AlignmentError("At least 3 control point pairs are required for 3D alignment.")

    src = np.array([cp.source_xyz for cp in control_points], dtype=np.float64)
    dst = np.array([cp.target_xyz for cp in control_points], dtype=np.float64)

    src_mean = src.mean(axis=0)
    dst_mean = dst.mean(axis=0)
    src_c = src - src_mean
    dst_c = dst - dst_mean

    cov = (dst_c.T @ src_c) / len(src)
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        S[2, 2] = -1.0

    R = U @ S @ Vt
    if allow_scale:
        var_src = float(np.mean(np.sum(src_c**2, axis=1)))
        if var_src < 1e-12:
            raise AlignmentError("Control points are degenerate (zero variance).")
        scale = float(np.sum(D * np.diag(S)) / var_src)
    else:
        scale = 1.0

    t = dst_mean - scale * (R @ src_mean)

    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = scale * R
    T[:3, 3] = t
    return T


def apply_transform_to_point_cloud(
    pcd: o3d.geometry.PointCloud,
    matrix_4x4: np.ndarray,
) -> o3d.geometry.PointCloud:
    out = o3d.geometry.PointCloud(pcd)
    out.transform(matrix_4x4)
    return out


def _load_reference_as_point_cloud(reference_path: Path, sample_count: int = 10000) -> o3d.geometry.PointCloud:
    ext = reference_path.suffix.lower()
    if ext == ".ply":
        pcd = o3d.io.read_point_cloud(str(reference_path))
        if len(pcd.points) > 0:
            return pcd
        mesh = o3d.io.read_triangle_mesh(str(reference_path))
        if len(mesh.triangles) > 0:
            return mesh.sample_points_uniformly(number_of_points=sample_count)
    elif ext in {".obj", ".glb", ".gltf", ".stl"}:
        loaded = trimesh.load(str(reference_path), force="mesh")
        if isinstance(loaded, trimesh.Scene):
            geoms = [g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)]
            if not geoms:
                raise AlignmentError(f"Reference file '{reference_path.name}' contains no mesh geometry.")
            loaded = trimesh.util.concatenate(geoms)
        if isinstance(loaded, trimesh.Trimesh) and len(loaded.vertices) > 0:
            pts, _ = trimesh.sample.sample_surface(loaded, min(sample_count, max(1000, len(loaded.vertices) * 4)))
            pcd = o3d.geometry.PointCloud()
            pcd.points = o3d.utility.Vector3dVector(np.asarray(pts, dtype=np.float64))
            return pcd

    raise AlignmentError(f"Unsupported or empty reference geometry file: '{reference_path.name}'.")


def compare_with_reference_geometry(
    *,
    reconstructed_pcd: o3d.geometry.PointCloud,
    reference_path: Path,
    unit: str = "meters",
    threshold_unit: float = 0.5,
) -> ReferenceComparisonMetrics:
    """
    Compute bidirectional point-to-point distance metrics (mean, median, RMSE, max, Chamfer)
    between the reconstructed point cloud/surface and a ground-truth reference geometry.
    """
    ref_pcd = _load_reference_as_point_cloud(reference_path)
    if len(reconstructed_pcd.points) == 0 or len(ref_pcd.points) == 0:
        raise AlignmentError("Both reconstructed and reference geometries must contain points.")

    d_rec_to_ref = np.asarray(reconstructed_pcd.compute_point_cloud_distance(ref_pcd), dtype=np.float64)
    d_ref_to_rec = np.asarray(ref_pcd.compute_point_cloud_distance(reconstructed_pcd), dtype=np.float64)

    mean_d = float(np.mean(d_rec_to_ref))
    median_d = float(np.median(d_rec_to_ref))
    rmse_d = float(np.sqrt(np.mean(d_rec_to_ref**2)))
    max_d = float(np.max(d_rec_to_ref))
    chamfer = float(np.mean(d_rec_to_ref) + np.mean(d_ref_to_rec))
    coverage = float(np.mean(d_rec_to_ref <= threshold_unit))

    return ReferenceComparisonMetrics(
        reference_filename=reference_path.name,
        unit=unit,
        method="open3d_bidirectional_point_to_point_distance",
        source_points_sampled=int(len(reconstructed_pcd.points)),
        reference_points_sampled=int(len(ref_pcd.points)),
        mean_distance=round(mean_d, 6),
        median_distance=round(median_d, 6),
        rmse=round(rmse_d, 6),
        max_distance=round(max_d, 6),
        chamfer_distance=round(chamfer, 6),
        threshold_unit=threshold_unit,
        coverage_ratio_within_threshold=round(coverage, 6),
    )

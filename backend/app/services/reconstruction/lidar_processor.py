"""LiDAR and point-cloud ingestion, CRS normalization, filtering, and segmentation (.las, .laz, .ply)."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import laspy
import numpy as np
import open3d as o3d
from pyproj import CRS, Transformer

from app.schemas.reconstruction import AlignmentStatus, PointCloudMetadata, ReconstructionConfig

ASPRS_CLASS_NAMES: dict[int, str] = {
    0: "never_classified",
    1: "unclassified",
    2: "ground",
    3: "low_vegetation",
    4: "medium_vegetation",
    5: "high_vegetation",
    6: "building",
    7: "low_point_noise",
    9: "water",
    17: "bridge_deck",
}


class PointCloudProcessingError(RuntimeError):
    """Raised when a point cloud file cannot be parsed or contains no valid points."""


@dataclass
class ProcessedPointCloud:
    metadata: PointCloudMetadata
    point_cloud: o3d.geometry.PointCloud
    local_origin: dict[str, float]
    alignment_status: AlignmentStatus
    downsampled_point_count: int
    filtered_point_count: int
    classification_stats: dict[str, int] = field(default_factory=dict)
    classification_method: Optional[str] = None
    warnings: list[str] = field(default_factory=list)


def _extract_las_crs(las: laspy.LasData) -> tuple[Optional[str], str]:
    """Extract CRS string and linear unit from LAS/LAZ VLRs if available."""
    try:
        crs_obj = las.header.parse_crs()
        if crs_obj is not None:
            py_crs = CRS.from_user_input(crs_obj)
            auth = py_crs.to_authority()
            crs_str = f"{auth[0]}:{auth[1]}" if auth else py_crs.to_string()
            unit = "meters"
            if py_crs.is_geographic:
                unit = "degrees"
            elif py_crs.axis_info:
                unit = (py_crs.axis_info[0].unit_name or "meters").lower()
            return crs_str, unit
    except Exception:
        pass
    return None, "unknown"


def _normalize_to_local_meters(
    points: np.ndarray,
    crs_str: Optional[str],
    unit: str,
) -> tuple[np.ndarray, dict[str, float], AlignmentStatus, str, list[str]]:
    """
    Convert raw point coordinates into a centered local metric coordinate frame.
    Note: GeoTwin's Three.js / glTF viewer uses Y-up (X=East, Y=Elevation, Z=-North or South),
    while Open3D reconstruction operates in X=East, Y=North, Z=Elevation and glTF export swaps Y/Z.
    Here we keep standard geospatial (X=East, Y=North, Z=Up) in meters.
    """
    warnings: list[str] = []
    pts = points.astype(np.float64, copy=True)

    if crs_str:
        try:
            src_crs = CRS.from_user_input(crs_str)
            if src_crs.is_geographic:
                # Project lon/lat to local UTM zone in meters
                mean_lon = float(np.mean(pts[:, 0]))
                mean_lat = float(np.mean(pts[:, 1]))
                utm_zone = int((mean_lon + 180.0) // 6.0) + 1
                epsg = 32600 + utm_zone if mean_lat >= 0 else 32700 + utm_zone
                dst_crs = CRS.from_epsg(epsg)
                transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
                xs, ys = transformer.transform(pts[:, 0], pts[:, 1])
                pts[:, 0] = xs
                pts[:, 1] = ys
                resolved_unit = "meters"
                alignment_status: AlignmentStatus = "georeferenced"
                warnings.append(f"Projected geographic CRS {crs_str} to EPSG:{epsg} (meters).")
            else:
                # Convert feet to meters if needed
                factor = 1.0
                if "foot" in unit or "feet" in unit or "ft" in unit:
                    factor = 0.3048006096012192 if "survey" in unit else 0.3048
                    pts *= factor
                    warnings.append(f"Converted coordinates from {unit} to meters (factor={factor:.6f}).")
                resolved_unit = "meters"
                alignment_status = "georeferenced"
        except Exception as exc:
            warnings.append(f"Could not parse CRS '{crs_str}': {exc}. Treating as unreferenced local.")
            resolved_unit = "local_units"
            alignment_status = "incompatible_crs"
    else:
        resolved_unit = "local_units"
        alignment_status = "unreferenced_local"
        warnings.append("Point cloud has no embedded CRS; reconstructed in standalone local coordinates.")

    origin_x = float(np.mean(pts[:, 0]))
    origin_y = float(np.mean(pts[:, 1]))
    origin_z = float(np.min(pts[:, 2]))
    pts[:, 0] -= origin_x
    pts[:, 1] -= origin_y
    pts[:, 2] -= origin_z

    local_origin = {"x": origin_x, "y": origin_y, "z": origin_z}
    return pts, local_origin, alignment_status, resolved_unit, warnings


def inspect_point_cloud_file(file_path: Path) -> PointCloudMetadata:
    """Inspect LAS, LAZ, or PLY metadata without running full reconstruction."""
    ext = file_path.suffix.lower().lstrip(".")
    if ext in {"las", "laz"}:
        try:
            las = laspy.read(str(file_path))
        except Exception as exc:
            raise PointCloudProcessingError(f"Failed to read {ext.upper()} file: {exc}") from exc

        total = int(len(las.points))
        if total == 0:
            raise PointCloudProcessingError(f"{ext.upper()} file contains 0 points.")

        xyz = np.vstack((las.x, las.y, las.z)).T
        valid_mask = np.isfinite(xyz).all(axis=1)
        valid_count = int(np.sum(valid_mask))
        if valid_count == 0:
            raise PointCloudProcessingError(f"{ext.upper()} file contains no finite points.")

        valid_xyz = xyz[valid_mask]
        crs_str, unit = _extract_las_crs(las)
        dims = set(las.point_format.dimension_names)
        has_rgb = {"red", "green", "blue"}.issubset(dims)
        has_intensity = "intensity" in dims
        has_cls = "classification" in dims

        cls_counts: dict[str, int] = {}
        if has_cls:
            vals, counts = np.unique(np.asarray(las.classification)[valid_mask], return_counts=True)
            for v, c in zip(vals.tolist(), counts.tolist()):
                label = ASPRS_CLASS_NAMES.get(int(v), f"class_{int(v)}")
                cls_counts[label] = int(c)

        return PointCloudMetadata(
            filename=file_path.name,
            format=ext,  # type: ignore[arg-type]
            point_count=total,
            valid_point_count=valid_count,
            crs=crs_str,
            unit=unit,
            bounds_min=[float(v) for v in np.min(valid_xyz, axis=0)],
            bounds_max=[float(v) for v in np.max(valid_xyz, axis=0)],
            has_rgb=has_rgb,
            has_intensity=has_intensity,
            has_classification=has_cls,
            source_classifications=cls_counts,
        )

    if ext == "ply":
        try:
            pcd = o3d.io.read_point_cloud(str(file_path))
        except Exception as exc:
            raise PointCloudProcessingError(f"Failed to read PLY file: {exc}") from exc

        pts = np.asarray(pcd.points)
        total = int(len(pts))
        if total == 0:
            raise PointCloudProcessingError("PLY file contains 0 points.")

        valid_mask = np.isfinite(pts).all(axis=1)
        valid_count = int(np.sum(valid_mask))
        if valid_count == 0:
            raise PointCloudProcessingError("PLY file contains no finite points.")

        valid_xyz = pts[valid_mask]
        return PointCloudMetadata(
            filename=file_path.name,
            format="ply",
            point_count=total,
            valid_point_count=valid_count,
            crs=None,
            unit="unknown",
            bounds_min=[float(v) for v in np.min(valid_xyz, axis=0)],
            bounds_max=[float(v) for v in np.max(valid_xyz, axis=0)],
            has_rgb=pcd.has_colors(),
            has_intensity=False,
            has_classification=False,
            source_classifications={},
        )

    raise PointCloudProcessingError(f"Unsupported point cloud format: .{ext}")


def load_and_process_point_cloud(
    file_path: Path,
    config: ReconstructionConfig,
) -> ProcessedPointCloud:
    """Load LAS/LAZ/PLY, remove invalid points, normalize CRS/units, downsample, filter, and segment."""
    meta = inspect_point_cloud_file(file_path)
    ext = meta.format
    warnings: list[str] = []

    if ext in {"las", "laz"}:
        las = laspy.read(str(file_path))
        xyz = np.vstack((las.x, las.y, las.z)).T
        valid_mask = np.isfinite(xyz).all(axis=1)
        xyz = xyz[valid_mask]

        colors: Optional[np.ndarray] = None
        if meta.has_rgb:
            rgb = np.vstack((las.red, las.green, las.blue)).T[valid_mask].astype(np.float64)
            max_val = float(np.max(rgb)) if len(rgb) > 0 else 1.0
            scale = 65535.0 if max_val > 255.0 else 255.0
            colors = np.clip(rgb / max(scale, 1.0), 0.0, 1.0)
        elif meta.has_intensity:
            inten = np.asarray(las.intensity)[valid_mask].astype(np.float64)
            hi = float(np.percentile(inten, 98)) if len(inten) > 0 else 1.0
            norm_i = np.clip(inten / max(hi, 1.0), 0.15, 0.95)
            colors = np.column_stack((norm_i * 0.8, norm_i * 0.88, norm_i))
    else:
        raw_pcd = o3d.io.read_point_cloud(str(file_path))
        xyz = np.asarray(raw_pcd.points)
        valid_mask = np.isfinite(xyz).all(axis=1)
        xyz = xyz[valid_mask]
        colors = np.asarray(raw_pcd.colors)[valid_mask] if raw_pcd.has_colors() else None

    if len(xyz) < meta.point_count:
        warnings.append(f"Removed {meta.point_count - len(xyz)} non-finite (NaN/Inf) points.")

    effective_crs = meta.crs or config.target_crs
    local_xyz, local_origin, alignment_status, resolved_unit, norm_warnings = _normalize_to_local_meters(
        xyz,
        effective_crs,
        meta.unit,
    )
    warnings.extend(norm_warnings)
    meta.unit = resolved_unit

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(local_xyz)
    if colors is not None and len(colors) == len(local_xyz):
        pcd.colors = o3d.utility.Vector3dVector(colors)

    # Configurable voxel downsampling
    if config.voxel_size > 0.0:
        pcd = pcd.voxel_down_sample(voxel_size=config.voxel_size)
    downsampled_count = len(pcd.points)

    # Statistical outlier removal
    if downsampled_count >= config.sor_nb_neighbors + 2:
        pcd, _ = pcd.remove_statistical_outlier(
            nb_neighbors=config.sor_nb_neighbors,
            std_ratio=config.sor_std_ratio,
        )
    filtered_count = len(pcd.points)
    if filtered_count < 10:
        raise PointCloudProcessingError(
            f"Too few points remaining after filtering ({filtered_count}); cannot reconstruct surface."
        )

    # Ground/non-ground classification
    classification_stats: dict[str, int] = {}
    classification_method: Optional[str] = None
    meaningful_source_classes = {
        k: v for k, v in meta.source_classifications.items() if k not in {"never_classified", "unclassified"}
    }
    if meta.has_classification and meaningful_source_classes:
        classification_stats = dict(meta.source_classifications)
        classification_method = "source_asprs_classification"
    elif config.run_ground_segmentation and filtered_count >= 50:
        try:
            pts_np = np.asarray(pcd.points)
            span_z = float(np.ptp(pts_np[:, 2]))
            dist_thresh = max(0.1, min(1.5, span_z * 0.05))
            _, inliers = pcd.segment_plane(
                distance_threshold=dist_thresh,
                ransac_n=3,
                num_iterations=250,
            )
            ground_count = len(inliers)
            non_ground_count = filtered_count - ground_count
            classification_stats = {
                "ground_plane_ransac": ground_count,
                "non_ground": non_ground_count,
            }
            classification_method = "open3d_ransac_ground_plane"
        except Exception as exc:
            warnings.append(f"Ground plane segmentation skipped: {exc}")

    return ProcessedPointCloud(
        metadata=meta,
        point_cloud=pcd,
        local_origin=local_origin,
        alignment_status=alignment_status,
        downsampled_point_count=downsampled_count,
        filtered_point_count=filtered_count,
        classification_stats=classification_stats,
        classification_method=classification_method,
        warnings=warnings,
    )

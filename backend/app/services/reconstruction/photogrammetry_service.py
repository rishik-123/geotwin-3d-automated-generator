"""COLMAP-based photogrammetry pipeline using pycolmap inside managed temporary workspaces."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np
import open3d as o3d
from PIL import ExifTags, Image

from app.schemas.reconstruction import ImageExifMetadata, ReconstructionConfig


class PhotogrammetryError(RuntimeError):
    """Raised when photogrammetry fails (e.g. insufficient overlap or invalid images)."""


@dataclass
class PhotogrammetryResult:
    point_cloud: o3d.geometry.PointCloud
    image_metadata: list[ImageExifMetadata]
    input_image_count: int
    registered_image_count: int
    point_count: int
    local_origin: dict[str, float]
    bounds_min: list[float]
    bounds_max: list[float]
    dense_used: bool = False
    failed_or_skipped_stages: list[str] = field(default_factory=list)
    known_limitations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _dms_to_decimal(dms: tuple, ref: str) -> Optional[float]:
    try:
        d, m, s = [float(x) for x in dms]
        val = d + m / 60.0 + s / 3600.0
        if ref in {"S", "W"}:
            val = -val
        return val
    except Exception:
        return None


def inspect_image_exif(image_path: Path) -> ImageExifMetadata:
    """Validate image readability and extract dimensions + EXIF metadata if present."""
    try:
        with Image.open(image_path) as im:
            width, height = im.size
            exif_raw = im.getexif()
    except Exception as exc:
        raise PhotogrammetryError(f"Invalid or unreadable image '{image_path.name}': {exc}") from exc

    make: Optional[str] = None
    model: Optional[str] = None
    focal_mm: Optional[float] = None
    has_gps = False
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None

    if exif_raw:
        tag_map = {ExifTags.TAGS.get(k, k): v for k, v in exif_raw.items()}
        make = str(tag_map["Make"]).strip() if "Make" in tag_map else None
        model = str(tag_map["Model"]).strip() if "Model" in tag_map else None
        if "FocalLength" in tag_map:
            try:
                focal_mm = float(tag_map["FocalLength"])
            except Exception:
                focal_mm = None
        gps_info = exif_raw.get_ifd(0x8825) if hasattr(exif_raw, "get_ifd") else None
        if gps_info:
            gps_map = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_info.items()}
            if "GPSLatitude" in gps_map and "GPSLatitudeRef" in gps_map:
                gps_lat = _dms_to_decimal(gps_map["GPSLatitude"], str(gps_map["GPSLatitudeRef"]))
            if "GPSLongitude" in gps_map and "GPSLongitudeRef" in gps_map:
                gps_lon = _dms_to_decimal(gps_map["GPSLongitude"], str(gps_map["GPSLongitudeRef"]))
            has_gps = gps_lat is not None and gps_lon is not None

    return ImageExifMetadata(
        filename=image_path.name,
        width=width,
        height=height,
        camera_make=make,
        camera_model=model,
        focal_length_mm=focal_mm,
        has_gps_exif=has_gps,
        gps_lat=gps_lat,
        gps_lon=gps_lon,
    )


def run_colmap_photogrammetry(
    *,
    image_paths: list[Path],
    workspace_dir: Path,
    config: ReconstructionConfig,
    on_stage: Optional[Callable[[str, int, str], None]] = None,
) -> PhotogrammetryResult:
    """
    Run COLMAP feature extraction, feature matching, and incremental SfM
    via pycolmap in a temporary workspace directory.
    """
    if len(image_paths) < 3:
        raise PhotogrammetryError(
            f"Photogrammetry requires at least 3 overlapping images (received {len(image_paths)})."
        )

    try:
        import pycolmap
    except ImportError as exc:
        raise PhotogrammetryError(f"pycolmap is not installed: {exc}") from exc

    if on_stage:
        on_stage("image_validation", 15, f"Validating {len(image_paths)} input images and EXIF metadata.")

    img_dir = workspace_dir / "images"
    sparse_dir = workspace_dir / "sparse"
    db_path = workspace_dir / "colmap.db"
    img_dir.mkdir(parents=True, exist_ok=True)
    sparse_dir.mkdir(parents=True, exist_ok=True)

    exif_list: list[ImageExifMetadata] = []
    warnings: list[str] = []
    missing_exif_count = 0

    for p in image_paths:
        meta = inspect_image_exif(p)
        exif_list.append(meta)
        if not meta.camera_model and not meta.focal_length_mm:
            missing_exif_count += 1

        # Copy/resize into COLMAP working image dir
        dst = img_dir / p.name
        img = cv2.imread(str(p))
        if img is None:
            raise PhotogrammetryError(f"OpenCV could not decode image '{p.name}'.")
        h, w = img.shape[:2]
        max_dim = max(w, h)
        if max_dim > config.max_image_size:
            scale = config.max_image_size / float(max_dim)
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(dst), img)

    if missing_exif_count > 0:
        warnings.append(
            f"{missing_exif_count}/{len(image_paths)} images lack EXIF focal/camera metadata; "
            "COLMAP will estimate intrinsics automatically."
        )

    if on_stage:
        on_stage("feature_extraction", 30, "Running COLMAP SIFT feature extraction.")

    try:
        pycolmap.extract_features(
            database_path=db_path,
            image_path=img_dir,
        )
    except Exception as exc:
        raise PhotogrammetryError(f"COLMAP feature extraction failed: {exc}") from exc

    if on_stage:
        on_stage("feature_matching", 45, f"Running COLMAP {config.matcher_type} feature matching.")

    try:
        if config.matcher_type == "sequential":
            pycolmap.match_sequential(database_path=db_path)
        else:
            pycolmap.match_exhaustive(database_path=db_path)
    except Exception as exc:
        raise PhotogrammetryError(f"COLMAP feature matching failed: {exc}") from exc

    if on_stage:
        on_stage("sparse_reconstruction", 60, "Running COLMAP incremental Structure-from-Motion.")

    try:
        maps = pycolmap.incremental_mapping(
            database_path=db_path,
            image_path=img_dir,
            output_path=sparse_dir,
        )
    except Exception as exc:
        raise PhotogrammetryError(f"COLMAP sparse reconstruction failed: {exc}") from exc

    if not maps:
        raise PhotogrammetryError(
            "COLMAP could not reconstruct any 3D model — insufficient image overlap or textureless scene."
        )

    # Pick the largest registered reconstruction
    best_rec = max(maps.values(), key=lambda r: r.num_reg_images())
    reg_count = int(best_rec.num_reg_images())
    if reg_count < 2 or best_rec.num_points3D() < 10:
        raise PhotogrammetryError(
            f"Insufficient image overlap: COLMAP registered only {reg_count} images and "
            f"{best_rec.num_points3D()} 3D points."
        )

    failed_or_skipped: list[str] = []
    known_limitations: list[str] = [
        "Photogrammetry without control points or reference measurements has arbitrary local scale and is not geographically aligned."
    ]

    # Dense MVS (PatchMatch) requires CUDA in COLMAP; check gracefully without failing sparse reconstruction
    dense_used = False
    if not getattr(pycolmap, "has_cuda", False):
        failed_or_skipped.append("dense_mvs_skipped (CUDA not available in CPU-only pycolmap build)")
        known_limitations.append(
            "Dense PatchMatch stereo requires CUDA; surface was reconstructed from COLMAP sparse SfM 3D points."
        )

    pts = []
    cols = []
    for pt3d in best_rec.points3D.values():
        xyz = np.asarray(pt3d.xyz, dtype=np.float64)
        if not np.isfinite(xyz).all():
            continue
        rgb = np.asarray(pt3d.color, dtype=np.float64) / 255.0
        pts.append(xyz)
        cols.append(np.clip(rgb, 0.0, 1.0))

    if len(pts) < 10:
        raise PhotogrammetryError(f"COLMAP produced too few valid 3D points ({len(pts)}).")

    xyz_arr = np.vstack(pts)
    rgb_arr = np.vstack(cols)

    # Center local coordinates around centroid, min Z = 0
    origin_x = float(np.mean(xyz_arr[:, 0]))
    origin_y = float(np.mean(xyz_arr[:, 1]))
    origin_z = float(np.min(xyz_arr[:, 2]))
    xyz_arr[:, 0] -= origin_x
    xyz_arr[:, 1] -= origin_y
    xyz_arr[:, 2] -= origin_z

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(xyz_arr)
    pcd.colors = o3d.utility.Vector3dVector(rgb_arr)

    return PhotogrammetryResult(
        point_cloud=pcd,
        image_metadata=exif_list,
        input_image_count=len(image_paths),
        registered_image_count=reg_count,
        point_count=len(xyz_arr),
        local_origin={"x": origin_x, "y": origin_y, "z": origin_z},
        bounds_min=[float(v) for v in np.min(xyz_arr, axis=0)],
        bounds_max=[float(v) for v in np.max(xyz_arr, axis=0)],
        dense_used=dense_used,
        failed_or_skipped_stages=failed_or_skipped,
        known_limitations=known_limitations,
        warnings=warnings,
    )

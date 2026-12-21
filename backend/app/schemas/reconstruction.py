"""Pydantic schemas for Phase 5 Advanced 3D Reconstruction (LiDAR, Point Clouds & Photogrammetry)."""

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.job import JobStatus, ProcessingLogEntry

ReconstructionMode = Literal["lidar", "photogrammetry"]
SurfaceMethod = Literal["poisson", "ball_pivoting", "alpha_shape"]
AlignmentStatus = Literal[
    "georeferenced",
    "control_point_aligned",
    "unreferenced_local",
    "incompatible_crs",
]
AssetRole = Literal["point_cloud", "image", "reference_geometry"]


class PointCloudMetadata(BaseModel):
    filename: str
    format: Literal["las", "laz", "ply"]
    point_count: int = 0
    valid_point_count: int = 0
    crs: Optional[str] = None
    unit: str = "unknown"
    bounds_min: list[float] = Field(default_factory=list)
    bounds_max: list[float] = Field(default_factory=list)
    has_rgb: bool = False
    has_intensity: bool = False
    has_classification: bool = False
    source_classifications: dict[str, int] = Field(default_factory=dict)


class ImageExifMetadata(BaseModel):
    filename: str
    width: int = 0
    height: int = 0
    camera_make: Optional[str] = None
    camera_model: Optional[str] = None
    focal_length_mm: Optional[float] = None
    has_gps_exif: bool = False
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None


class ControlPointPair(BaseModel):
    label: Optional[str] = None
    source_xyz: list[float] = Field(..., min_length=3, max_length=3)
    target_xyz: list[float] = Field(..., min_length=3, max_length=3)


class ReconstructionConfig(BaseModel):
    surface_method: SurfaceMethod = "poisson"
    voxel_size: float = Field(default=0.0, ge=0.0, le=50.0, description="0 disables voxel downsampling")
    sor_nb_neighbors: int = Field(default=20, ge=4, le=200)
    sor_std_ratio: float = Field(default=2.0, ge=0.5, le=10.0)
    poisson_depth: int = Field(default=8, ge=4, le=12)
    poisson_density_quantile: float = Field(default=0.05, ge=0.0, le=0.5)
    run_ground_segmentation: bool = True
    matcher_type: Literal["exhaustive", "sequential"] = "exhaustive"
    max_image_size: int = Field(default=1600, ge=320, le=4096)
    target_crs: Optional[str] = None
    control_points: list[ControlPointPair] = Field(default_factory=list)


class ReferenceComparisonMetrics(BaseModel):
    reference_filename: str
    unit: str = "meters"
    method: str = "open3d_bidirectional_point_to_point_distance"
    source_points_sampled: int = 0
    reference_points_sampled: int = 0
    mean_distance: float = 0.0
    median_distance: float = 0.0
    rmse: float = 0.0
    max_distance: float = 0.0
    chamfer_distance: float = 0.0
    threshold_unit: float = 0.5
    coverage_ratio_within_threshold: float = 0.0


class ReconstructionQualityReport(BaseModel):
    mode: ReconstructionMode
    input_files: list[str] = Field(default_factory=list)
    input_formats: list[str] = Field(default_factory=list)
    input_image_count: int = 0
    registered_image_count: int = 0
    imported_point_count: int = 0
    valid_point_count: int = 0
    downsampled_point_count: int = 0
    filtered_point_count: int = 0
    bounds_min: list[float] = Field(default_factory=list)
    bounds_max: list[float] = Field(default_factory=list)
    crs: Optional[str] = None
    unit: str = "unknown"
    classification_stats: dict[str, int] = Field(default_factory=dict)
    classification_method: Optional[str] = None
    surface_method: SurfaceMethod = "poisson"
    reconstructed_vertex_count: int = 0
    reconstructed_face_count: int = 0
    mesh_file_size_bytes: int = 0
    has_vertex_colors: bool = False
    texture_available: bool = False
    alignment_status: AlignmentStatus = "unreferenced_local"
    local_origin: dict[str, float] = Field(default_factory=dict)
    transformation_matrix: Optional[list[list[float]]] = None
    reference_comparison: Optional[ReferenceComparisonMetrics] = None
    failed_or_skipped_stages: list[str] = Field(default_factory=list)
    known_limitations: list[str] = Field(default_factory=list)


class ReconstructionAssetRecord(BaseModel):
    id: str
    filename: str
    role: AssetRole
    format: str
    size_bytes: int
    bucket: str
    object_key: str
    sha256: str
    content_type: str
    storage_backend: str = "rustfs"
    metadata: dict[str, Any] = Field(default_factory=dict)
    uploaded_at: datetime


class ReconstructionSessionCreate(BaseModel):
    project_name: str = Field(..., min_length=2, max_length=120)
    mode: ReconstructionMode


class ReconstructionSessionResponse(BaseModel):
    id: str
    project_name: str
    mode: ReconstructionMode
    status: JobStatus
    current_stage: str
    progress_percent: int = Field(ge=0, le=100)
    assets: list[ReconstructionAssetRecord] = Field(default_factory=list)
    config: ReconstructionConfig = Field(default_factory=ReconstructionConfig)
    model_url: Optional[str] = None
    glb_bucket: Optional[str] = None
    glb_object_key: Optional[str] = None
    glb_sha256: Optional[str] = None
    quality_report: Optional[ReconstructionQualityReport] = None
    logs: list[ProcessingLogEntry] = Field(default_factory=list)
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None

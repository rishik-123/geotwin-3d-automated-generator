"""Pydantic schemas for Phase 4 Resource-Based Digital Twin Generation."""

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

ResourceType = Literal["geojson", "pdf", "image"]
ResourceStatus = Literal["uploaded", "processing", "processed", "failed"]
ConflictResolution = Literal["pending", "keep_primary", "keep_secondary", "keep_both"]


class ResourceRecord(BaseModel):
    id: str
    session_id: str
    filename: str
    resource_type: ResourceType
    content_type: str
    size_bytes: int
    storage_backend: str
    bucket: Optional[str] = None
    object_key: Optional[str] = None
    sha256: Optional[str] = None
    status: ResourceStatus = "uploaded"
    page_count: Optional[int] = None
    selected_pages: list[int] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    uploaded_at: datetime


class ControlPointPair(BaseModel):
    pdf_x: float
    pdf_y: float
    lon: float
    lat: float


class GeoreferenceRequest(BaseModel):
    resource_id: Optional[str] = None
    control_points: list[ControlPointPair] = Field(default_factory=list)
    target_bbox: Optional[list[float]] = Field(default=None, min_length=4, max_length=4)


class GeoreferenceInfo(BaseModel):
    status: Literal["georeferenced", "unreferenced"] = "unreferenced"
    method: Optional[str] = None
    target_crs: str = "EPSG:4326"
    bbox: Optional[list[float]] = None
    rmse_meters: Optional[float] = None
    transform_params: dict[str, Any] = Field(default_factory=dict)
    detail: str = "Not yet georeferenced"


class FeatureConflict(BaseModel):
    id: str
    layer: str
    primary_source: str
    secondary_source: str
    primary_name: Optional[str] = None
    secondary_name: Optional[str] = None
    overlap_score: float = 0.0
    reason: str
    resolution: ConflictResolution = "pending"


class ProcessResourcesRequest(BaseModel):
    pdf_pages: dict[str, list[int]] = Field(default_factory=dict)
    georeference: Optional[GeoreferenceRequest] = None
    include_osm_context: bool = False


class IntegrateResourcesRequest(BaseModel):
    confirmed: bool = True
    conflict_resolutions: dict[str, ConflictResolution] = Field(default_factory=dict)


class ResourceProcessingReport(BaseModel):
    total_resources_uploaded: int = 0
    successfully_processed: int = 0
    failed_resources: int = 0
    failed_details: list[str] = Field(default_factory=list)
    features_by_source: dict[str, int] = Field(default_factory=dict)
    valid_geometries: int = 0
    invalid_or_repaired_geometries: int = 0
    unsupported_or_skipped: int = 0
    duplicate_features: int = 0
    conflicting_features: int = 0
    features_requiring_review: int = 0
    georeferencing: GeoreferenceInfo = Field(default_factory=GeoreferenceInfo)
    provenance_notes: list[str] = Field(default_factory=list)


class ResourceSessionResponse(BaseModel):
    id: str
    project_name: str
    status: Literal["draft", "processing", "ready_for_review", "integrated", "failed"] = "draft"
    resources: list[ResourceRecord] = Field(default_factory=list)
    georeferencing: GeoreferenceInfo = Field(default_factory=GeoreferenceInfo)
    conflicts: list[FeatureConflict] = Field(default_factory=list)
    extracted_preview: dict[str, Any] = Field(default_factory=dict)
    report: Optional[ResourceProcessingReport] = None
    integrated_job_id: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

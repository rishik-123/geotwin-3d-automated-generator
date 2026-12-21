"""Generation job and quality report schemas."""

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.project import GenerationMode

JobStatus = Literal["queued", "running", "completed", "failed"]
LogLevel = Literal["info", "warning", "error"]


class WithResourcesInput(BaseModel):
    geojson_filename: Optional[str] = None
    geojson_feature_count: Optional[int] = Field(default=None, ge=0)
    pdf_filename: Optional[str] = None
    image_filenames: list[str] = Field(default_factory=list)


class WithoutResourcesInput(BaseModel):
    query: str = Field(..., min_length=2, max_length=250)
    display_name: Optional[str] = None
    bbox: Optional[list[float]] = Field(
        default=None,
        min_length=4,
        max_length=4,
        description="[minLon, minLat, maxLon, maxLat] in EPSG:4326",
    )
    confirmed: bool = False


class JobCreateRequest(BaseModel):
    project_name: str = Field(..., min_length=2, max_length=120)
    mode: GenerationMode
    with_resources: Optional[WithResourcesInput] = None
    without_resources: Optional[WithoutResourcesInput] = None
    simulate_failure: bool = False


class ProcessingLogEntry(BaseModel):
    timestamp: datetime
    stage: str
    level: LogLevel
    message: str


class QualityReport(BaseModel):
    """Structured accuracy and coverage report. Never fabricates numerical accuracy percentages."""

    buildings_detected: int = 0
    buildings_with_known_heights: int = 0
    buildings_with_estimated_heights: int = 0
    road_coverage: str
    terrain_source_and_resolution: str
    image_source_coverage: str
    missing_data: list[str] = Field(default_factory=list)
    processing_errors: list[str] = Field(default_factory=list)
    overall_quality_category: str


class JobResponse(BaseModel):
    id: str
    project_id: str
    project_name: str
    mode: GenerationMode
    status: JobStatus
    current_stage: str
    progress_percent: int = Field(ge=0, le=100)
    pipeline_implemented: bool = False
    model_url: Optional[str] = None
    error_message: Optional[str] = None
    retry_count: int = 0
    logs: list[ProcessingLogEntry] = Field(default_factory=list)
    quality_report: Optional[QualityReport] = None
    generation_manifest: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None

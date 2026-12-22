"""Project schemas."""

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.job import JobResponse

GenerationMode = Literal["with_resources", "without_resources"]


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    mode: GenerationMode
    location_label: Optional[str] = Field(default=None, max_length=200)


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    location_label: Optional[str] = Field(default=None, max_length=200)


class ProjectSummary(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    mode: GenerationMode
    location_label: Optional[str] = None
    latest_job_id: Optional[str] = None
    latest_job_status: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ProjectDetailResponse(BaseModel):
    project: ProjectSummary
    jobs: list[JobResponse] = Field(default_factory=list)
    resources: list[dict[str, Any]] = Field(default_factory=list)
    latest_model_url: Optional[str] = None
    model_available: bool = False


class DashboardOverview(BaseModel):
    total_projects: int
    total_jobs: int
    active_jobs: int
    completed_jobs: int
    failed_jobs: int
    storage: dict[str, Any] = Field(default_factory=dict)

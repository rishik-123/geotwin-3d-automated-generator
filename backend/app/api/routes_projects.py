"""Project management endpoints with search, filtering, overview stats, and RustFS verification."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.config import Settings, get_settings
from app.schemas.project import (
    DashboardOverview,
    ProjectCreate,
    ProjectDetailResponse,
    ProjectSummary,
    ProjectUpdate,
)
from app.services.job_store import job_store
from app.services.storage_service import StorageService

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


@router.get("/overview", response_model=DashboardOverview, summary="Get dashboard overview and RustFS stats")
def get_dashboard_overview(settings: Settings = Depends(get_settings)) -> DashboardOverview:
    stats = job_store.get_overview_stats()
    try:
        storage_stats = StorageService(settings).get_storage_stats()
    except Exception as exc:
        storage_stats = {"backend": settings.storage_primary_backend, "status": "unavailable", "detail": str(exc)}
    return DashboardOverview(**stats, storage=storage_stats)


@router.get("", response_model=list[ProjectSummary], summary="List, search, and filter projects")
def list_projects(
    q: Optional[str] = Query(default=None, max_length=120),
    mode: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ProjectSummary]:
    return job_store.list_projects(q=q, mode=mode, status=status_filter, limit=limit, offset=offset)


@router.post("", response_model=ProjectSummary, status_code=status.HTTP_201_CREATED, summary="Create a project")
def create_project(payload: ProjectCreate) -> ProjectSummary:
    return job_store.create_project(payload)


@router.get("/{project_id}", response_model=ProjectSummary, summary="Get project by ID")
def get_project(project_id: str) -> ProjectSummary:
    project = job_store.get_project(project_id)
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.patch("/{project_id}", response_model=ProjectSummary, summary="Update project metadata")
def update_project(project_id: str, payload: ProjectUpdate) -> ProjectSummary:
    updated = job_store.update_project(
        project_id,
        name=payload.name,
        description=payload.description,
        location_label=payload.location_label,
    )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return updated


@router.get("/{project_id}/details", response_model=ProjectDetailResponse, summary="Get full project history and assets")
def get_project_details(project_id: str, settings: Settings = Depends(get_settings)) -> ProjectDetailResponse:
    project = job_store.get_project(project_id)
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    jobs = job_store.list_project_jobs(project_id)
    resources = job_store.list_project_resources(project_id)
    storage = StorageService(settings)

    # Verify RustFS existence for resources and latest GLB without returning secrets
    for res in resources:
        try:
            res["exists_in_storage"] = storage.object_exists(res["object_key"])
        except Exception:
            res["exists_in_storage"] = False

    latest_model_url: Optional[str] = None
    model_available = False
    for j in jobs:
        if j.status == "completed" and j.model_url:
            latest_model_url = j.model_url
            obj_key = (j.generation_manifest or {}).get("object_key") or f"models/{j.id}/scene.glb"
            try:
                model_available = storage.object_exists(obj_key)
            except Exception:
                model_available = False
            break

    return ProjectDetailResponse(
        project=project,
        jobs=jobs,
        resources=resources,
        latest_model_url=latest_model_url,
        model_available=model_available,
    )

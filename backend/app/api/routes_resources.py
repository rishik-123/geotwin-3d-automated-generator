"""REST endpoints for Phase 4 Resource-Based Digital Twin Generation (Mode A)."""

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.schemas.job import JobResponse
from app.schemas.resource import (
    GeoreferenceRequest,
    IntegrateResourcesRequest,
    ProcessResourcesRequest,
    ResourceRecord,
    ResourceSessionResponse,
)
from app.services.job_store import job_store
from app.services.resources.resource_integration_service import resource_service
from app.services.storage_service import StorageError
from app.services.worker import execute_3d_generation_job

router = APIRouter(prefix="/api/v1/resources", tags=["resources"])


class SessionCreateRequest(BaseModel):
    project_name: str = Field(..., min_length=2, max_length=120)


@router.post("/sessions", response_model=ResourceSessionResponse, status_code=status.HTTP_201_CREATED)
def create_resource_session(payload: SessionCreateRequest) -> ResourceSessionResponse:
    return resource_service.create_session(payload.project_name)


@router.get("/sessions/{session_id}", response_model=ResourceSessionResponse)
def get_resource_session(session_id: str) -> ResourceSessionResponse:
    session = resource_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource session not found")
    return session


@router.post("/sessions/{session_id}/upload", response_model=list[ResourceRecord])
async def upload_resources(
    session_id: str,
    files: list[UploadFile] = File(...),
    settings: Settings = Depends(get_settings),
) -> list[ResourceRecord]:
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No files provided.")

    uploaded: list[ResourceRecord] = []
    for f in files:
        data = await f.read()
        if len(data) > settings.max_resource_file_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File '{f.filename}' exceeds maximum allowed size ({settings.max_resource_file_bytes} bytes).",
            )
        try:
            rec = resource_service.add_uploaded_file(
                session_id=session_id,
                filename=f.filename or "unnamed",
                data=data,
                content_type=f.content_type or "application/octet-stream",
                settings=settings,
            )
            uploaded.append(rec)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except StorageError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return uploaded


@router.post("/sessions/{session_id}/process", response_model=ResourceSessionResponse)
def process_session_resources(
    session_id: str,
    payload: ProcessResourcesRequest,
    settings: Settings = Depends(get_settings),
) -> ResourceSessionResponse:
    try:
        return resource_service.process_session(session_id=session_id, payload=payload, settings=settings)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/georeference", response_model=ResourceSessionResponse)
def georeference_session_resources(session_id: str, payload: GeoreferenceRequest) -> ResourceSessionResponse:
    try:
        return resource_service.georeference_session(session_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/integrate", response_model=ResourceSessionResponse)
def integrate_session_resources(
    session_id: str,
    payload: IntegrateResourcesRequest,
    settings: Settings = Depends(get_settings),
) -> ResourceSessionResponse:
    try:
        updated, _job_id = resource_service.integrate_to_unified_dataset(
            session_id=session_id,
            req=payload,
            store=job_store,
            settings=settings,
        )
        return updated
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/generate-3d", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def generate_3d_from_session(session_id: str, background_tasks: BackgroundTasks) -> JobResponse:
    session = resource_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource session not found")
    if not session.integrated_job_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Integrate and confirm resources before starting 3D generation.",
        )
    ds_job = job_store.get_job(session.integrated_job_id)
    if not ds_job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integrated dataset job not found")
    gen_job = job_store.create_3d_generation_job(ds_job)
    background_tasks.add_task(execute_3d_generation_job, job_store, gen_job.id, ds_job.id)
    return gen_job

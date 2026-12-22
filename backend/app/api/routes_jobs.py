"""Generation job endpoints."""

from typing import Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Response, status

from app.core.config import Settings, get_settings
from app.schemas.job import JobCreateRequest, JobResponse, ProcessingLogEntry
from app.services.generation.gltf_exporter import GenerationManifest
from app.services.job_store import job_store
from app.services.storage_service import StorageService
from app.services.unified_geo import UnifiedGeographicDataset
from app.services.worker import execute_3d_generation_job, execute_generation_job

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.post("", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED, summary="Enqueue a generation job")
def create_generation_job(payload: JobCreateRequest, background_tasks: BackgroundTasks) -> JobResponse:
    job = job_store.create_job(payload)
    background_tasks.add_task(execute_generation_job, job_store, job.id, payload)
    return job


@router.get("", response_model=list[JobResponse], summary="List all generation jobs")
def list_generation_jobs() -> list[JobResponse]:
    return job_store.list_jobs()


@router.get("/{job_id}", response_model=JobResponse, summary="Get generation job status and logs")
def get_generation_job(job_id: str) -> JobResponse:
    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found")
    return job


@router.get(
    "/{job_id}/dataset",
    response_model=UnifiedGeographicDataset,
    summary="Get validated unified geographic dataset (GeoJSON + terrain metadata) for a job",
)
def get_job_dataset(job_id: str) -> UnifiedGeographicDataset:
    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found")
    dataset = job_store.get_dataset(job_id)
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No geographic dataset available for this job yet.",
        )
    return dataset


@router.post("/{job_id}/retry", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED, summary="Retry a failed job")
def retry_generation_job(job_id: str, background_tasks: BackgroundTasks) -> JobResponse:
    try:
        result = job_store.prepare_retry(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found")
    updated_job, orig_payload, ds_job_id = result
    if ds_job_id:
        background_tasks.add_task(execute_3d_generation_job, job_store, updated_job.id, ds_job_id)
    elif orig_payload:
        background_tasks.add_task(execute_generation_job, job_store, updated_job.id, orig_payload)
    return updated_job


@router.get("/{job_id}/logs", response_model=list[ProcessingLogEntry], summary="Get filtered/paginated job logs")
def get_job_logs(
    job_id: str,
    level: Optional[str] = Query(default=None),
    stage: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> list[ProcessingLogEntry]:
    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found")
    logs = list(job.logs)
    if level:
        logs = [l for l in logs if l.level == level]
    if stage:
        sl = stage.lower()
        logs = [l for l in logs if sl in l.stage.lower()]
    return logs[offset : offset + limit]


@router.get("/{job_id}/report/export", summary="Export quality report as downloadable JSON")
def export_quality_report(job_id: str) -> Response:
    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found")
    if not job.quality_report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No quality report available for this job.")
    payload = {
        "job_id": job.id,
        "project_id": job.project_id,
        "project_name": job.project_name,
        "mode": job.mode,
        "status": job.status,
        "created_at": job.created_at.isoformat(),
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "quality_report": job.quality_report.model_dump(),
        "generation_manifest": job.generation_manifest,
    }
    import json

    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="geotwin-report-{job.id}.json"'},
    )


@router.post(
    "/{dataset_job_id}/generate-3d",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Generate 3D GLB twin from an existing validated geographic dataset",
)
def trigger_3d_generation(dataset_job_id: str, background_tasks: BackgroundTasks) -> JobResponse:
    dataset_job = job_store.get_job(dataset_job_id)
    if not dataset_job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source dataset job not found")
    dataset = job_store.get_dataset(dataset_job_id)
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Source job does not have a validated geographic dataset yet.",
        )
    gen_job = job_store.create_3d_generation_job(dataset_job)
    background_tasks.add_task(execute_3d_generation_job, job_store, gen_job.id, dataset_job_id)
    return gen_job


@router.get(
    "/{job_id}/manifest",
    response_model=GenerationManifest,
    summary="Get 3D generation manifest, statistics, and warnings",
)
def get_generation_manifest(job_id: str) -> GenerationManifest:
    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found")
    manifest = job_store.get_manifest(job_id)
    if not manifest:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No 3D generation manifest available.")
    return manifest


@router.get(
    "/{job_id}/model",
    summary="Download generated 3D GLB model binary",
    responses={200: {"content": {"model/gltf-binary": {}}}},
)
def get_generated_model(job_id: str) -> Response:
    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found")
    settings: Settings = get_settings()
    glb_bytes = StorageService(settings).load_glb(job_id)
    if not glb_bytes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated GLB model not found.")
    return Response(
        content=glb_bytes,
        media_type="model/gltf-binary",
        headers={"Content-Disposition": f'inline; filename="{job_id}.glb"'},
    )

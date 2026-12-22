"""Persistent thread-safe store backed by PostgreSQL, Redis, and RustFS."""

from datetime import datetime, timezone
import json
from threading import Lock
from typing import Any, Optional
import uuid

from app.core.config import Settings, get_settings
from app.schemas.job import JobCreateRequest, JobResponse, JobStatus, ProcessingLogEntry, QualityReport
from app.schemas.project import ProjectCreate, ProjectSummary
from app.services.cache_service import CacheService
from app.services.persistence_service import PersistenceService
from app.services.storage_service import StorageService
from app.services.unified_geo import UnifiedGeographicDataset

MAX_JOB_RETRIES = 3
DATASET_REDIS_TTL_SECONDS = 7 * 24 * 3600


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobStore:
    """Thread-safe repository for projects, jobs, datasets, logs, and 3D manifests."""

    def __init__(self, settings: Optional[Settings] = None, auto_hydrate: bool = True) -> None:
        self._lock = Lock()
        self._settings = settings or get_settings()
        self._persistence = PersistenceService(self._settings)
        self._projects: dict[str, ProjectSummary] = {}
        self._jobs: dict[str, JobResponse] = {}
        self._job_requests: dict[str, JobCreateRequest] = {}
        self._dataset_links: dict[str, str] = {}
        self._datasets: dict[str, Any] = {}

        self._manifests: dict[str, Any] = {}
        self._persistence_enabled = True

        if auto_hydrate:
            self.hydrate_from_db()

    def hydrate_from_db(self) -> int:
        """Recover interrupted jobs and hydrate projects/jobs/logs from PostgreSQL on startup."""
        if not self._persistence_enabled:
            return 0
        recovered = self._persistence.recover_interrupted_jobs()
        projects, jobs, requests, links = self._persistence.load_all()
        with self._lock:
            self._projects.update(projects)
            self._jobs.update(jobs)
            self._job_requests.update(requests)
            self._dataset_links.update(links)
            for jid, j in jobs.items():
                if j.generation_manifest:
                    self._manifests[jid] = j.generation_manifest
        return recovered


    def create_project(self, payload: ProjectCreate) -> ProjectSummary:
        now = utc_now()
        project_id = str(uuid.uuid4())
        project = ProjectSummary(
            id=project_id,
            name=payload.name,
            description=payload.description,
            mode=payload.mode,
            location_label=payload.location_label,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._projects[project_id] = project
        if self._persistence_enabled:
            self._persistence.upsert_project(project)
        return project

    def update_project(
        self,
        project_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        location_label: Optional[str] = None,
    ) -> Optional[ProjectSummary]:
        with self._lock:
            proj = self._projects.get(project_id)
            if not proj:
                return None
            updated = proj.model_copy(
                update={
                    "name": name if name is not None else proj.name,
                    "description": description if description is not None else proj.description,
                    "location_label": location_label if location_label is not None else proj.location_label,
                    "updated_at": utc_now(),
                }
            )
            self._projects[project_id] = updated
        if self._persistence_enabled:
            self._persistence.upsert_project(updated)
        return updated

    def list_projects(
        self,
        *,
        q: Optional[str] = None,
        mode: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ProjectSummary]:
        with self._lock:
            items = sorted(self._projects.values(), key=lambda p: p.created_at, reverse=True)
        if q:
            ql = q.strip().lower()
            items = [
                p
                for p in items
                if ql in p.name.lower() or (p.location_label and ql in p.location_label.lower())
            ]
        if mode:
            items = [p for p in items if p.mode == mode]
        if status:
            items = [p for p in items if p.latest_job_status == status]
        return items[offset : offset + limit]

    def get_project(self, project_id: str) -> Optional[ProjectSummary]:
        with self._lock:
            return self._projects.get(project_id)

    def list_project_jobs(self, project_id: str) -> list[JobResponse]:
        with self._lock:
            return sorted(
                [j for j in self._jobs.values() if j.project_id == project_id],
                key=lambda j: j.created_at,
                reverse=True,
            )

    def list_project_resources(self, project_id: str) -> list[dict[str, Any]]:
        if not self._persistence_enabled:
            return []
        return self._persistence.list_project_resources(project_id)

    def record_resource_ref(
        self,
        *,
        resource_id: str,
        project_id: str,
        job_id: Optional[str],
        filename: str,
        resource_type: str,
        bucket: str,
        object_key: str,
        sha256: Optional[str],
        size_bytes: int,
        content_type: str,
    ) -> None:
        if self._persistence_enabled:
            self._persistence.record_resource_ref(
                resource_id=resource_id,
                project_id=project_id,
                job_id=job_id,
                filename=filename,
                resource_type=resource_type,
                bucket=bucket,
                object_key=object_key,
                sha256=sha256,
                size_bytes=size_bytes,
                content_type=content_type,
            )

    def create_job(self, payload: JobCreateRequest) -> JobResponse:
        now = utc_now()
        project_id = str(uuid.uuid4())
        job_id = str(uuid.uuid4())

        location_label = None
        if payload.without_resources:
            location_label = payload.without_resources.display_name or payload.without_resources.query

        project = ProjectSummary(
            id=project_id,
            name=payload.project_name,
            description=f"Created via {payload.mode.replace('_', ' ')} mode",
            mode=payload.mode,
            location_label=location_label,
            latest_job_id=job_id,
            latest_job_status="queued",
            created_at=now,
            updated_at=now,
        )

        initial_log = ProcessingLogEntry(
            timestamp=now,
            stage="queue",
            level="info",
            message=f"Job queued for project '{payload.project_name}' (mode={payload.mode}).",
        )

        job = JobResponse(
            id=job_id,
            project_id=project_id,
            project_name=payload.project_name,
            mode=payload.mode,
            status="queued",
            current_stage="Queued for background worker",
            progress_percent=0,
            pipeline_implemented=False,
            model_url=None,
            logs=[initial_log],
            created_at=now,
            updated_at=now,
        )

        with self._lock:
            self._projects[project_id] = project
            self._jobs[job_id] = job
            self._job_requests[job_id] = payload

        if self._persistence_enabled:
            self._persistence.upsert_project(project)
            self._persistence.upsert_job(job, job_type="acquisition", request_payload=payload)
            self._persistence.append_job_log(job_id, initial_log)

        return job

    def list_jobs(
        self,
        *,
        status: Optional[str] = None,
        mode: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[JobResponse]:
        with self._lock:
            items = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
        if status:
            items = [j for j in items if j.status == status]
        if mode:
            items = [j for j in items if j.mode == mode]
        return items[offset : offset + limit]

    def get_job(self, job_id: str) -> Optional[JobResponse]:
        with self._lock:
            return self._jobs.get(job_id)

    def update_job(
        self,
        job_id: str,
        *,
        status: Optional[JobStatus] = None,
        current_stage: Optional[str] = None,
        progress_percent: Optional[int] = None,
        pipeline_implemented: Optional[bool] = None,
        model_url: Optional[str] = None,
        error_message: Optional[str] = None,
        quality_report: Optional[QualityReport] = None,
        generation_manifest: Optional[dict[str, Any]] = None,
        log_entry: Optional[ProcessingLogEntry] = None,
        completed: bool = False,
    ) -> Optional[JobResponse]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None

            if status is not None and job.status == "completed" and status != "completed":
                status = job.status

            now = utc_now()
            logs = list(job.logs)
            if log_entry:
                logs.append(log_entry)

            updated = job.model_copy(
                update={
                    "status": status if status is not None else job.status,
                    "current_stage": current_stage if current_stage is not None else job.current_stage,
                    "progress_percent": progress_percent if progress_percent is not None else job.progress_percent,
                    "pipeline_implemented": (
                        pipeline_implemented if pipeline_implemented is not None else job.pipeline_implemented
                    ),
                    "model_url": model_url if model_url is not None else job.model_url,
                    "error_message": error_message if error_message is not None else job.error_message,
                    "quality_report": quality_report if quality_report is not None else job.quality_report,
                    "generation_manifest": (
                        generation_manifest if generation_manifest is not None else job.generation_manifest
                    ),
                    "logs": logs,
                    "updated_at": now,
                    "completed_at": now if completed else job.completed_at,
                }
            )
            self._jobs[job_id] = updated

            project = self._projects.get(job.project_id)
            if project:
                updated_proj = project.model_copy(
                    update={
                        "latest_job_status": updated.status,
                        "updated_at": now,
                    }
                )
                self._projects[job.project_id] = updated_proj
            else:
                updated_proj = None

        if self._persistence_enabled:
            self._persistence.upsert_job(
                updated,
                job_type="3d_generation" if job_id in self._dataset_links else "acquisition",
                dataset_job_id=self._dataset_links.get(job_id),
            )
            if log_entry:
                self._persistence.append_job_log(job_id, log_entry)
            if updated_proj:
                self._persistence.upsert_project(updated_proj, model_url=updated.model_url)

        return updated

    def set_dataset(self, job_id: str, dataset: Any) -> None:
        with self._lock:
            self._datasets[job_id] = dataset

        # Persist dataset JSON in Redis + RustFS so it survives backend restarts without local disk bloat
        try:
            payload = dataset.model_dump() if hasattr(dataset, "model_dump") else dataset
            CacheService(self._settings).set_json(
                f"geotwin:dataset:{job_id}", payload, ttl_seconds=DATASET_REDIS_TTL_SECONDS
            )
            if self._settings.storage_primary_backend == "rustfs":
                StorageService(self._settings).upload_bytes(
                    object_key=f"datasets/{job_id}/dataset.json",
                    data=json.dumps(payload).encode("utf-8"),
                    content_type="application/json",
                    resource_type="unified_dataset",
                    job_id=job_id,
                )
        except Exception:
            pass

    def get_dataset(self, job_id: str) -> Optional[Any]:
        with self._lock:
            ds = self._datasets.get(job_id)
        if ds is not None:
            return ds

        try:
            cached = CacheService(self._settings).get_json(f"geotwin:dataset:{job_id}")
            if cached:
                ds_obj = UnifiedGeographicDataset(**cached)
                with self._lock:
                    self._datasets[job_id] = ds_obj
                return ds_obj
        except Exception:
            pass

        try:
            if self._settings.storage_primary_backend == "rustfs":
                raw = StorageService(self._settings).download_object(f"datasets/{job_id}/dataset.json")
                ds_obj = UnifiedGeographicDataset(**json.loads(raw.decode("utf-8")))
                with self._lock:
                    self._datasets[job_id] = ds_obj
                return ds_obj
        except Exception:
            pass

        return None

    def set_manifest(self, job_id: str, manifest: Any) -> None:
        with self._lock:
            self._manifests[job_id] = manifest

    def get_manifest(self, job_id: str) -> Optional[Any]:
        with self._lock:
            return self._manifests.get(job_id)

    def create_3d_generation_job(self, dataset_job: JobResponse) -> JobResponse:
        now = utc_now()
        job_id = str(uuid.uuid4())
        initial_log = ProcessingLogEntry(
            timestamp=now,
            stage="queue",
            level="info",
            message=f"3D generation job queued for dataset '{dataset_job.id}' ({dataset_job.project_name}).",
        )
        job = JobResponse(
            id=job_id,
            project_id=dataset_job.project_id,
            project_name=f"{dataset_job.project_name} (3D)",
            mode=dataset_job.mode,
            status="queued",
            current_stage="Queued for 3D generation",
            progress_percent=0,
            pipeline_implemented=True,
            model_url=None,
            logs=[initial_log],
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._jobs[job_id] = job
            self._dataset_links[job_id] = dataset_job.id
            proj = self._projects.get(dataset_job.project_id)
            if proj:
                updated_proj = proj.model_copy(
                    update={"latest_job_id": job_id, "latest_job_status": "queued", "updated_at": now}
                )
                self._projects[dataset_job.project_id] = updated_proj
            else:
                updated_proj = None

        if self._persistence_enabled:
            self._persistence.upsert_job(job, job_type="3d_generation", dataset_job_id=dataset_job.id)
            self._persistence.append_job_log(job_id, initial_log)
            if updated_proj:
                self._persistence.upsert_project(updated_proj)

        return job

    def get_job_request(self, job_id: str) -> Optional[JobCreateRequest]:
        with self._lock:
            return self._job_requests.get(job_id)

    def get_dataset_job_id(self, job_id: str) -> Optional[str]:
        with self._lock:
            return self._dataset_links.get(job_id)

    def prepare_retry(self, job_id: str) -> Optional[tuple[JobResponse, Optional[JobCreateRequest], Optional[str]]]:
        with self._lock:
            job = self._jobs.get(job_id)
            req = self._job_requests.get(job_id)
            ds_job_id = self._dataset_links.get(job_id)
            if not job or (not req and not ds_job_id):
                return None
            if job.status not in ("failed", "queued"):
                raise ValueError(f"Only failed jobs can be retried (current status: {job.status}).")
            if job.retry_count >= MAX_JOB_RETRIES:
                raise ValueError(f"Maximum retry limit ({MAX_JOB_RETRIES}) reached for this job.")
            if req and req.simulate_failure:
                req = req.model_copy(update={"simulate_failure": False})
                self._job_requests[job_id] = req

            now = utc_now()
            logs = list(job.logs)
            retry_log = ProcessingLogEntry(
                timestamp=now,
                stage="retry",
                level="info",
                message=f"Job re-queued for retry (attempt #{job.retry_count + 1}).",
            )
            logs.append(retry_log)
            updated = job.model_copy(
                update={
                    "status": "queued",
                    "current_stage": "Queued for retry",
                    "progress_percent": 0,
                    "error_message": None,
                    "retry_count": job.retry_count + 1,
                    "logs": logs,
                    "updated_at": now,
                    "completed_at": None,
                }
            )
            self._jobs[job_id] = updated

        if self._persistence_enabled:
            self._persistence.upsert_job(
                updated,
                job_type="3d_generation" if ds_job_id else "acquisition",
                request_payload=req,
                dataset_job_id=ds_job_id,
            )
            self._persistence.append_job_log(job_id, retry_log)

        return updated, req, ds_job_id

    def get_overview_stats(self) -> dict[str, int]:
        with self._lock:
            jobs = list(self._jobs.values())
            projects = list(self._projects.values())
        return {
            "total_projects": len(projects),
            "total_jobs": len(jobs),
            "active_jobs": sum(1 for j in jobs if j.status in ("queued", "running")),
            "completed_jobs": sum(1 for j in jobs if j.status == "completed"),
            "failed_jobs": sum(1 for j in jobs if j.status == "failed"),
        }

    def clear(self) -> None:
        """Clear in-memory state (used by isolated unit tests)."""
        self._persistence_enabled = False
        with self._lock:
            self._projects.clear()
            self._jobs.clear()
            self._job_requests.clear()
            self._dataset_links.clear()
            self._datasets.clear()
            self._manifests.clear()


job_store = JobStore()

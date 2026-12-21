"""In-memory thread-safe store for projects, generation jobs, datasets, and 3D manifests."""

from datetime import datetime, timezone
from threading import Lock
from typing import Any, Optional
import uuid

from app.schemas.job import JobCreateRequest, JobResponse, JobStatus, ProcessingLogEntry, QualityReport
from app.schemas.project import ProjectCreate, ProjectSummary


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobStore:
    """Thread-safe repository for projects, jobs, datasets, and 3D manifests."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._projects: dict[str, ProjectSummary] = {}
        self._jobs: dict[str, JobResponse] = {}
        self._job_requests: dict[str, JobCreateRequest] = {}
        self._datasets: dict[str, Any] = {}

        self._manifests: dict[str, Any] = {}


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
        return project

    def list_projects(self) -> list[ProjectSummary]:
        with self._lock:
            return sorted(self._projects.values(), key=lambda p: p.created_at, reverse=True)

    def get_project(self, project_id: str) -> Optional[ProjectSummary]:
        with self._lock:
            return self._projects.get(project_id)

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

        return job

    def list_jobs(self) -> list[JobResponse]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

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
                self._projects[job.project_id] = project.model_copy(
                    update={
                        "latest_job_status": updated.status,
                        "updated_at": now,
                    }
                )
            return updated

    def set_dataset(self, job_id: str, dataset: Any) -> None:
        with self._lock:
            self._datasets[job_id] = dataset

    def get_dataset(self, job_id: str) -> Optional[Any]:
        with self._lock:
            return self._datasets.get(job_id)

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
            proj = self._projects.get(dataset_job.project_id)
            if proj:
                self._projects[dataset_job.project_id] = proj.model_copy(
                    update={"latest_job_id": job_id, "latest_job_status": "queued", "updated_at": now}
                )
        return job

    def get_job_request(self, job_id: str) -> Optional[JobCreateRequest]:
        with self._lock:
            return self._job_requests.get(job_id)

    def prepare_retry(self, job_id: str) -> Optional[tuple[JobResponse, JobCreateRequest]]:
        with self._lock:
            job = self._jobs.get(job_id)
            req = self._job_requests.get(job_id)
            if not job or not req:
                return None
            now = utc_now()
            logs = list(job.logs)
            logs.append(
                ProcessingLogEntry(
                    timestamp=now,
                    stage="retry",
                    level="info",
                    message=f"Job re-queued for retry (attempt #{job.retry_count + 1}).",
                )
            )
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
            return updated, req

    def clear(self) -> None:
        with self._lock:
            self._projects.clear()
            self._jobs.clear()
            self._job_requests.clear()
            self._datasets.clear()
            self._manifests.clear()


job_store = JobStore()

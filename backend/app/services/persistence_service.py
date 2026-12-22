"""PostgreSQL persistence layer for Phase 7 projects, jobs, logs, and RustFS resource references."""

import json
import logging
from typing import Any, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import Settings
from app.schemas.job import JobCreateRequest, JobResponse, ProcessingLogEntry, QualityReport
from app.schemas.project import ProjectSummary

logger = logging.getLogger(__name__)

# Backward-compatible DDL + column migrations (never drops existing data)
_PHASE7_MIGRATIONS = [
    """
    CREATE TABLE IF NOT EXISTS projects (
        id UUID PRIMARY KEY,
        name VARCHAR(120) NOT NULL,
        description TEXT,
        mode VARCHAR(32) NOT NULL,
        location_label VARCHAR(200),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    "ALTER TABLE projects ADD COLUMN IF NOT EXISTS latest_job_id UUID;",
    "ALTER TABLE projects ADD COLUMN IF NOT EXISTS latest_job_status VARCHAR(32);",
    "ALTER TABLE projects ADD COLUMN IF NOT EXISTS model_url TEXT;",
    """
    CREATE TABLE IF NOT EXISTS generation_jobs (
        id UUID PRIMARY KEY,
        project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
        mode VARCHAR(32) NOT NULL,
        status VARCHAR(32) NOT NULL,
        current_stage VARCHAR(120) NOT NULL,
        progress_percent INTEGER NOT NULL DEFAULT 0,
        error_message TEXT,
        quality_report JSONB,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        completed_at TIMESTAMPTZ
    );
    """,
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS project_name VARCHAR(120);",
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS job_type VARCHAR(48) DEFAULT 'acquisition';",
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS pipeline_implemented BOOLEAN DEFAULT FALSE;",
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS model_url TEXT;",
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS retry_count INTEGER DEFAULT 0;",
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS request_payload JSONB;",
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS generation_manifest JSONB;",
    "ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS dataset_job_id UUID;",
    """
    CREATE TABLE IF NOT EXISTS job_logs (
        id BIGSERIAL PRIMARY KEY,
        job_id UUID NOT NULL REFERENCES generation_jobs(id) ON DELETE CASCADE,
        timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        stage VARCHAR(120) NOT NULL,
        level VARCHAR(16) NOT NULL,
        message TEXT NOT NULL
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_job_logs_job_id_ts ON job_logs (job_id, id);",
    """
    CREATE TABLE IF NOT EXISTS project_resources (
        id UUID PRIMARY KEY,
        project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        job_id UUID REFERENCES generation_jobs(id) ON DELETE SET NULL,
        filename VARCHAR(255) NOT NULL,
        resource_type VARCHAR(48) NOT NULL,
        bucket VARCHAR(120) NOT NULL,
        object_key TEXT NOT NULL,
        sha256 VARCHAR(128),
        size_bytes BIGINT NOT NULL DEFAULT 0,
        content_type VARCHAR(120),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_project_resources_proj ON project_resources (project_id);",
]


class PersistenceService:
    """Handles safe PostgreSQL persistence for projects, jobs, logs, and RustFS object references."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._engine: Optional[Engine] = None
        self._schema_ready = False

    def _get_engine(self) -> Engine:
        if self._engine is None:
            self._engine = create_engine(
                self._settings.database_url,
                pool_pre_ping=True,
                connect_args={"connect_timeout": 4},
            )
        return self._engine

    def ensure_schema(self) -> bool:
        if self._schema_ready:
            return True
        try:
            engine = self._get_engine()
            with engine.begin() as conn:
                for stmt in _PHASE7_MIGRATIONS:
                    conn.execute(text(stmt))
            self._schema_ready = True
            return True
        except Exception as exc:
            logger.warning("PostgreSQL schema initialization skipped (unavailable): %s", exc)
            return False

    def recover_interrupted_jobs(self) -> int:
        """Mark any jobs left in queued/running from a previous crash/restart as failed so they can be safely retried."""
        if not self.ensure_schema():
            return 0
        try:
            engine = self._get_engine()
            with engine.begin() as conn:
                rows = conn.execute(
                    text(
                        """
                        UPDATE generation_jobs
                        SET status = 'failed',
                            current_stage = 'Interrupted by server restart',
                            error_message = 'Worker restarted while job was in progress. Use Retry to resume safely.',
                            updated_at = NOW()
                        WHERE status IN ('queued', 'running')
                        RETURNING id, project_id;
                        """
                    )
                ).fetchall()
                for row in rows:
                    conn.execute(
                        text(
                            """
                            INSERT INTO job_logs (job_id, stage, level, message)
                            VALUES (:job_id, 'recovery', 'warning', 'Job interrupted by backend restart; marked failed for safe retry.')
                            """
                        ),
                        {"job_id": str(row.id)},
                    )
                    if row.project_id:
                        conn.execute(
                            text(
                                """
                                UPDATE projects
                                SET latest_job_status = 'failed', updated_at = NOW()
                                WHERE id = :pid AND latest_job_id = :jid;
                                """
                            ),
                            {"pid": str(row.project_id), "jid": str(row.id)},
                        )
                return len(rows)
        except Exception as exc:
            logger.warning("Failed to recover interrupted jobs: %s", exc)
            return 0

    def upsert_project(self, project: ProjectSummary, model_url: Optional[str] = None) -> None:
        if not self.ensure_schema():
            return
        try:
            engine = self._get_engine()
            with engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO projects (
                            id, name, description, mode, location_label,
                            latest_job_id, latest_job_status, model_url, created_at, updated_at
                        )
                        VALUES (
                            :id, :name, :description, :mode, :location_label,
                            :latest_job_id, :latest_job_status, :model_url, :created_at, :updated_at
                        )
                        ON CONFLICT (id) DO UPDATE SET
                            name = EXCLUDED.name,
                            description = COALESCE(EXCLUDED.description, projects.description),
                            location_label = COALESCE(EXCLUDED.location_label, projects.location_label),
                            latest_job_id = COALESCE(EXCLUDED.latest_job_id, projects.latest_job_id),
                            latest_job_status = COALESCE(EXCLUDED.latest_job_status, projects.latest_job_status),
                            model_url = COALESCE(EXCLUDED.model_url, projects.model_url),
                            updated_at = EXCLUDED.updated_at;
                        """
                    ),
                    {
                        "id": project.id,
                        "name": project.name,
                        "description": project.description,
                        "mode": project.mode,
                        "location_label": project.location_label,
                        "latest_job_id": project.latest_job_id,
                        "latest_job_status": project.latest_job_status,
                        "model_url": model_url,
                        "created_at": project.created_at,
                        "updated_at": project.updated_at,
                    },
                )
        except Exception as exc:
            logger.warning("Could not persist project %s: %s", project.id, exc)

    def upsert_job(
        self,
        job: JobResponse,
        *,
        job_type: str = "acquisition",
        request_payload: Optional[JobCreateRequest] = None,
        dataset_job_id: Optional[str] = None,
    ) -> None:
        if not self.ensure_schema():
            return
        try:
            engine = self._get_engine()
            with engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO generation_jobs (
                            id, project_id, project_name, mode, job_type, status,
                            current_stage, progress_percent, pipeline_implemented,
                            model_url, error_message, retry_count, request_payload,
                            quality_report, generation_manifest, dataset_job_id,
                            created_at, updated_at, completed_at
                        )
                        VALUES (
                            :id, :project_id, :project_name, :mode, :job_type, :status,
                            :current_stage, :progress_percent, :pipeline_implemented,
                            :model_url, :error_message, :retry_count, CAST(:request_payload AS jsonb),
                            CAST(:quality_report AS jsonb), CAST(:generation_manifest AS jsonb), :dataset_job_id,
                            :created_at, :updated_at, :completed_at
                        )
                        ON CONFLICT (id) DO UPDATE SET
                            project_name = EXCLUDED.project_name,
                            status = EXCLUDED.status,
                            current_stage = EXCLUDED.current_stage,
                            progress_percent = EXCLUDED.progress_percent,
                            pipeline_implemented = EXCLUDED.pipeline_implemented,
                            model_url = COALESCE(EXCLUDED.model_url, generation_jobs.model_url),
                            error_message = EXCLUDED.error_message,
                            retry_count = EXCLUDED.retry_count,
                            quality_report = COALESCE(EXCLUDED.quality_report, generation_jobs.quality_report),
                            generation_manifest = COALESCE(EXCLUDED.generation_manifest, generation_jobs.generation_manifest),
                            dataset_job_id = COALESCE(EXCLUDED.dataset_job_id, generation_jobs.dataset_job_id),
                            updated_at = EXCLUDED.updated_at,
                            completed_at = EXCLUDED.completed_at;
                        """
                    ),
                    {
                        "id": job.id,
                        "project_id": job.project_id,
                        "project_name": job.project_name,
                        "mode": job.mode,
                        "job_type": job_type,
                        "status": job.status,
                        "current_stage": job.current_stage,
                        "progress_percent": job.progress_percent,
                        "pipeline_implemented": job.pipeline_implemented,
                        "model_url": job.model_url,
                        "error_message": job.error_message,
                        "retry_count": job.retry_count,
                        "request_payload": request_payload.model_dump_json() if request_payload else None,
                        "quality_report": job.quality_report.model_dump_json() if job.quality_report else None,
                        "generation_manifest": json.dumps(job.generation_manifest) if job.generation_manifest else None,
                        "dataset_job_id": dataset_job_id,
                        "created_at": job.created_at,
                        "updated_at": job.updated_at,
                        "completed_at": job.completed_at,
                    },
                )
        except Exception as exc:
            logger.warning("Could not persist job %s: %s", job.id, exc)

    def append_job_log(self, job_id: str, entry: ProcessingLogEntry) -> None:
        if not self.ensure_schema():
            return
        try:
            engine = self._get_engine()
            with engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO job_logs (job_id, timestamp, stage, level, message)
                        VALUES (:job_id, :ts, :stage, :level, :message);
                        """
                    ),
                    {
                        "job_id": job_id,
                        "ts": entry.timestamp,
                        "stage": entry.stage[:120],
                        "level": entry.level,
                        "message": entry.message,
                    },
                )
        except Exception as exc:
            logger.warning("Could not append log for job %s: %s", job_id, exc)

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
        if not self.ensure_schema():
            return
        try:
            engine = self._get_engine()
            with engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO project_resources (
                            id, project_id, job_id, filename, resource_type,
                            bucket, object_key, sha256, size_bytes, content_type
                        )
                        VALUES (
                            :id, :project_id, :job_id, :filename, :resource_type,
                            :bucket, :object_key, :sha256, :size_bytes, :content_type
                        )
                        ON CONFLICT (id) DO NOTHING;
                        """
                    ),
                    {
                        "id": resource_id,
                        "project_id": project_id,
                        "job_id": job_id,
                        "filename": filename[:255],
                        "resource_type": resource_type[:48],
                        "bucket": bucket[:120],
                        "object_key": object_key,
                        "sha256": sha256,
                        "size_bytes": size_bytes,
                        "content_type": content_type[:120],
                    },
                )
        except Exception as exc:
            logger.warning("Could not persist resource reference %s: %s", resource_id, exc)

    def load_all(
        self,
    ) -> tuple[
        dict[str, ProjectSummary],
        dict[str, JobResponse],
        dict[str, JobCreateRequest],
        dict[str, str],
    ]:
        """Load persisted projects, jobs, original requests, and dataset_job_id links from PostgreSQL."""
        projects: dict[str, ProjectSummary] = {}
        jobs: dict[str, JobResponse] = {}
        requests: dict[str, JobCreateRequest] = {}
        dataset_links: dict[str, str] = {}

        if not self.ensure_schema():
            return projects, jobs, requests, dataset_links

        try:
            engine = self._get_engine()
            with engine.connect() as conn:
                p_rows = conn.execute(
                    text(
                        """
                        SELECT id, name, description, mode, location_label,
                               latest_job_id, latest_job_status, created_at, updated_at
                        FROM projects
                        ORDER BY created_at DESC;
                        """
                    )
                ).fetchall()
                for r in p_rows:
                    pid = str(r.id)
                    projects[pid] = ProjectSummary(
                        id=pid,
                        name=r.name,
                        description=r.description,
                        mode=r.mode,
                        location_label=r.location_label,
                        latest_job_id=str(r.latest_job_id) if r.latest_job_id else None,
                        latest_job_status=r.latest_job_status,
                        created_at=r.created_at,
                        updated_at=r.updated_at,
                    )

                log_rows = conn.execute(
                    text(
                        """
                        SELECT job_id, timestamp, stage, level, message
                        FROM job_logs
                        ORDER BY id ASC;
                        """
                    )
                ).fetchall()
                logs_by_job: dict[str, list[ProcessingLogEntry]] = {}
                for lr in log_rows:
                    jid = str(lr.job_id)
                    logs_by_job.setdefault(jid, []).append(
                        ProcessingLogEntry(
                            timestamp=lr.timestamp,
                            stage=lr.stage,
                            level=lr.level,
                            message=lr.message,
                        )
                    )

                j_rows = conn.execute(
                    text(
                        """
                        SELECT id, project_id, project_name, mode, status, current_stage,
                               progress_percent, pipeline_implemented, model_url, error_message,
                               retry_count, request_payload, quality_report, generation_manifest,
                               dataset_job_id, created_at, updated_at, completed_at
                        FROM generation_jobs
                        ORDER BY created_at DESC;
                        """
                    )
                ).fetchall()
                for jr in j_rows:
                    jid = str(jr.id)
                    pid = str(jr.project_id) if jr.project_id else jid
                    pname = jr.project_name or (projects[pid].name if pid in projects else "Untitled Project")
                    qr = QualityReport(**jr.quality_report) if jr.quality_report else None
                    jobs[jid] = JobResponse(
                        id=jid,
                        project_id=pid,
                        project_name=pname,
                        mode=jr.mode,
                        status=jr.status,
                        current_stage=jr.current_stage,
                        progress_percent=jr.progress_percent,
                        pipeline_implemented=bool(jr.pipeline_implemented),
                        model_url=jr.model_url,
                        error_message=jr.error_message,
                        retry_count=jr.retry_count or 0,
                        logs=logs_by_job.get(jid, []),
                        quality_report=qr,
                        generation_manifest=jr.generation_manifest,
                        created_at=jr.created_at,
                        updated_at=jr.updated_at,
                        completed_at=jr.completed_at,
                    )
                    if jr.request_payload:
                        try:
                            requests[jid] = JobCreateRequest(**jr.request_payload)
                        except Exception:
                            pass
                    if jr.dataset_job_id:
                        dataset_links[jid] = str(jr.dataset_job_id)
        except Exception as exc:
            logger.warning("Could not load persisted state from PostgreSQL: %s", exc)

        return projects, jobs, requests, dataset_links

    def list_project_resources(self, project_id: str) -> list[dict[str, Any]]:
        if not self.ensure_schema():
            return []
        try:
            engine = self._get_engine()
            with engine.connect() as conn:
                rows = conn.execute(
                    text(
                        """
                        SELECT id, project_id, job_id, filename, resource_type,
                               bucket, object_key, sha256, size_bytes, content_type, created_at
                        FROM project_resources
                        WHERE project_id = :pid
                        ORDER BY created_at DESC;
                        """
                    ),
                    {"pid": project_id},
                ).fetchall()
                return [
                    {
                        "id": str(r.id),
                        "project_id": str(r.project_id),
                        "job_id": str(r.job_id) if r.job_id else None,
                        "filename": r.filename,
                        "resource_type": r.resource_type,
                        "bucket": r.bucket,
                        "object_key": r.object_key,
                        "sha256": r.sha256,
                        "size_bytes": int(r.size_bytes),
                        "content_type": r.content_type,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in rows
                ]
        except Exception as exc:
            logger.warning("Could not list project resources: %s", exc)
            return []

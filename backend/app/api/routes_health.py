"""Health and readiness endpoints."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services.health_service import check_database, check_redis, check_storage
from app.services.storage_service import StorageService

router = APIRouter(prefix="/api/v1/health", tags=["health"])


@router.get("", response_model=HealthResponse, summary="Liveness check")
def get_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Dependency readiness check")
def get_readiness(settings: Settings = Depends(get_settings)) -> ReadinessResponse:
    db_check = check_database(settings)
    redis_check = check_redis(settings)
    storage_check = check_storage(settings)
    overall = (
        "ready"
        if (db_check.status == "ok" and redis_check.status == "ok" and storage_check.status == "ok")
        else "degraded"
    )
    return ReadinessResponse(
        status=overall,
        checks={
            "database": db_check,
            "redis": redis_check,
            "storage": storage_check,
        },
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/storage", summary="RustFS object storage statistics")
def get_storage_stats(settings: Settings = Depends(get_settings)) -> dict:
    return StorageService(settings).get_storage_stats()

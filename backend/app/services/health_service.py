"""Health and readiness probe services for PostgreSQL/PostGIS and Redis."""

from sqlalchemy import create_engine, text
import redis

from app.core.config import Settings
from app.schemas.health import DependencyCheck
from app.services.storage_service import StorageService


def check_database(settings: Settings) -> DependencyCheck:
    """Check PostgreSQL/PostGIS connectivity without hanging."""
    try:
        engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2},
        )
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return DependencyCheck(status="ok", detail="PostgreSQL connection succeeded")
    except Exception as exc:
        return DependencyCheck(status="unavailable", detail=f"Database unavailable: {type(exc).__name__}")


def check_redis(settings: Settings) -> DependencyCheck:
    """Check Redis connectivity without hanging."""
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)
        if client.ping():
            client.close()
            return DependencyCheck(status="ok", detail="Redis PING succeeded")
        client.close()
        return DependencyCheck(status="unavailable", detail="Redis PING returned False")
    except Exception as exc:
        return DependencyCheck(status="unavailable", detail=f"Redis unavailable: {type(exc).__name__}")


def check_storage(settings: Settings) -> DependencyCheck:
    """Check RustFS/S3 object storage bucket connectivity without exposing credentials."""
    try:
        storage = StorageService(settings)
        bucket = storage.ensure_bucket()
        return DependencyCheck(status="ok", detail=f"RustFS S3 bucket '{bucket}' reachable")
    except Exception as exc:
        return DependencyCheck(status="unavailable", detail=f"RustFS unavailable: {type(exc).__name__}")

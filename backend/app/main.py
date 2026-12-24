"""FastAPI application entry point for GeoTwin 3D."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_auth import router as auth_router
from app.api.routes_geo import router as geo_router
from app.api.routes_health import router as health_router
from app.api.routes_jobs import router as jobs_router
from app.api.routes_projects import router as projects_router
from app.api.routes_reconstruction import router as reconstruction_router
from app.api.routes_resources import router as resources_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Automated 3D Digital Twin Generation Platform API (Phase 3)",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(geo_router)
    app.include_router(projects_router)
    app.include_router(jobs_router)
    app.include_router(resources_router)
    app.include_router(reconstruction_router)

    return app


app = create_app()

"""Core application configuration."""

from functools import lru_cache
from typing import Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "GeoTwin 3D"

    app_version: str = "0.3.0-phase3"

    app_version: str = "0.2.0-phase2"
    app_env: str = "development"
    log_level: str = "INFO"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = "postgresql+psycopg://geotwin:geotwin_dev_password@localhost:5432/geotwin_db"
    redis_url: str = "redis://localhost:6379/0"

    s3_endpoint_url: str = "http://127.0.0.1:9000"
    s3_access_key: Optional[str] = None
    s3_secret_key: Optional[str] = None
    s3_bucket_name: str = "geotwin-assets"
    s3_region: str = "us-east-1"
    s3_addressing_style: str = "path"
    s3_multipart_threshold_bytes: int = 8 * 1024 * 1024
    storage_primary_backend: str = "rustfs"
    storage_allow_local_fallback: bool = False
    local_models_dir: str = "data/models"
    local_resources_dir: str = "data/resources"
    local_temp_dir: str = "data/tmp"
    max_resource_file_bytes: int = 50 * 1024 * 1024

    # External Provider Settings (never expose secrets to frontend)
    geocoding_provider: str = "nominatim"
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    nominatim_user_agent: str = "GeoTwin3D/0.3 (https://github.com/rishik-123/geotwin-3d-automated-generator)"
    graphhopper_api_key: Optional[str] = None
    graphhopper_base_url: str = "https://graphhopper.com/api/1"

    overpass_base_url: str = "https://overpass-api.de/api/interpreter"
    overpass_fallback_urls: str = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
    elevation_api_url: str = "https://api.open-meteo.com/v1/elevation"
    copernicus_dem_geotiff_path: Optional[str] = None

    # Guardrails & Rate Limits
    max_aoi_area_km2: float = 250.0
    min_aoi_area_km2: float = 0.0001
    max_overpass_elements: int = 40000
    provider_timeout_seconds: float = 25.0
    provider_max_retries: int = 2
    cache_ttl_seconds: int = 86400

    # Phase 3: 3D Generation Engine Defaults
    default_building_height_m: float = 12.0
    default_level_height_m: float = 3.2
    default_main_road_width_m: float = 11.0
    default_residential_road_width_m: float = 6.5
    default_pedestrian_path_width_m: float = 2.4
    terrain_grid_resolution: int = 24

    # Phase 2: External Provider Settings (never expose secrets to frontend)
    geocoding_provider: str = "nominatim"
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    nominatim_user_agent: str = "GeoTwin3D/0.2 (https://github.com/rishik-123/geotwin-3d-automated-generator)"
    graphhopper_api_key: Optional[str] = None
    graphhopper_base_url: str = "https://graphhopper.com/api/1"

    overpass_base_url: str = "https://overpass-api.de/api/interpreter"
    overpass_fallback_urls: str = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
    elevation_api_url: str = "https://api.open-meteo.com/v1/elevation"
    copernicus_dem_geotiff_path: Optional[str] = None

    # Guardrails & Rate Limits
    max_aoi_area_km2: float = 25.0
    min_aoi_area_km2: float = 0.0001
    max_overpass_elements: int = 15000
    provider_timeout_seconds: float = 25.0
    provider_max_retries: int = 2
    cache_ttl_seconds: int = 86400

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, v: str) -> str:
        if isinstance(v, str):
            if v.startswith("postgres://"):
                return "postgresql+psycopg://" + v[len("postgres://") :]
            if v.startswith("postgresql://"):
                return "postgresql+psycopg://" + v[len("postgresql://") :]
        return v

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def overpass_endpoints(self) -> list[str]:
        urls = [self.overpass_base_url] + [
            u.strip() for u in self.overpass_fallback_urls.split(",") if u.strip()
        ]
        seen: set[str] = set()
        return [u for u in urls if not (u in seen or seen.add(u))]


@lru_cache
def get_settings() -> Settings:
    return Settings()

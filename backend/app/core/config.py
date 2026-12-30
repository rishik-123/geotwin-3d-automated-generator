"""Core application configuration."""

from functools import lru_cache
from typing import Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "GeoTwin 3D"
    app_version: str = "0.3.0-phase3"
    app_env: str = "development"
    log_level: str = "INFO"

    # Admin Authentication
    admin_username: str = "admin"
    admin_password: str = "geotwin-admin-2026"
    auth_secret_key: str = "geotwin-dev-secret-change-in-prod"
    auth_token_ttl_hours: int = 24

    # Microsoft Entra ID (OIDC v2.0) SSO
    microsoft_sso_enabled: bool = False
    microsoft_tenant_id: str = "organizations"
    microsoft_client_id: Optional[str] = None
    microsoft_client_secret: Optional[str] = None
    microsoft_redirect_uri: str = "http://localhost:8000/api/v1/auth/sso/microsoft/callback"
    microsoft_sso_scopes: str = "openid profile email"
    microsoft_sso_allowed_emails: str = ""
    microsoft_sso_allowed_domains: str = ""
    microsoft_sso_allow_all_tenant_users: bool = False
    sso_state_ttl_seconds: int = 600
    sso_handoff_ttl_seconds: int = 60
    frontend_base_url: str = "http://localhost:5173"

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

    # Overture Maps GeoParquet Provider (DuckDB HTTPFS + Spatial)
    overture_enabled: bool = True
    overture_stac_catalog_url: str = "https://stac.overturemaps.org/catalog.json"
    overture_release: str = "2026-12-16.0"
    overture_auto_discover_release: bool = True
    overture_s3_bucket: str = "overturemaps-us-west-2"
    overture_s3_region: str = "us-west-2"
    overture_query_timeout_seconds: float = 150.0
    overture_max_buildings: int = 15000
    overture_fetch_building_parts: bool = True
    overture_memory_limit: str = "180MB"
    overture_threads: int = 1

    # Satellite Orthophoto Imagery (Esri World Imagery XYZ tiles, no API key required)
    satellite_imagery_enabled: bool = True
    satellite_tile_url_template: str = (
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
    )
    satellite_max_zoom: int = 18
    satellite_max_tiles: int = 25
    satellite_texture_max_px: int = 1024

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

    @property
    def microsoft_sso_is_configured(self) -> bool:
        return bool(
            self.microsoft_sso_enabled
            and self.microsoft_tenant_id.strip()
            and self.microsoft_client_id
            and self.microsoft_client_secret
        )

    @property
    def microsoft_is_pinned_tenant(self) -> bool:
        return self.microsoft_tenant_id.strip().lower() not in {
            "",
            "common",
            "organizations",
            "consumers",
        }

    @property
    def microsoft_discovery_url(self) -> str:
        return (
            f"https://login.microsoftonline.com/"
            f"{self.microsoft_tenant_id.strip()}/v2.0/.well-known/openid-configuration"
        )

    @property
    def microsoft_allowed_email_set(self) -> set[str]:
        return {
            e.strip().lower()
            for e in self.microsoft_sso_allowed_emails.split(",")
            if e.strip()
        }

    @property
    def microsoft_allowed_domain_set(self) -> set[str]:
        return {
            d.strip().lstrip("@").lower()
            for d in self.microsoft_sso_allowed_domains.split(",")
            if d.strip()
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()

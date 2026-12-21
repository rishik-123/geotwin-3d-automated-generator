"""Terrain and elevation provider adapter (Copernicus DEM via Rasterio GeoTIFF or Open-Meteo)."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import hashlib
from typing import Literal, Optional

import httpx
from pydantic import BaseModel
import rasterio
from rasterio.windows import from_bounds

from app.core.config import Settings
from app.services.cache_service import CacheService


class TerrainMetadata(BaseModel):
    source_name: str
    licence: str
    resolution_m: Optional[float] = None
    crs: str = "EPSG:4326"
    acquisition_date: str
    coverage_bbox: list[float]
    min_elevation_m: Optional[float] = None
    max_elevation_m: Optional[float] = None
    mean_elevation_m: Optional[float] = None
    sample_count: int = 0
    grid_elevations: Optional[list[list[float]]] = None
    status: Literal["available", "unavailable"]
    detail: str


class ElevationProvider(ABC):
    """Abstract interface for terrain/elevation providers."""

    @abstractmethod
    def acquire_terrain(self, bbox: list[float]) -> TerrainMetadata:
        raise NotImplementedError


class RasterioGeoTIFFProvider(ElevationProvider):
    """Reads elevation metadata and statistics from a Copernicus DEM / local GeoTIFF using Rasterio."""

    def __init__(self, geotiff_path: str) -> None:
        self._geotiff_path = geotiff_path

    def acquire_terrain(self, bbox: list[float]) -> TerrainMetadata:
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            with rasterio.open(self._geotiff_path) as src:
                min_lon, min_lat, max_lon, max_lat = bbox
                window = from_bounds(min_lon, min_lat, max_lon, max_lat, src.transform)
                data = src.read(1, window=window, masked=True)
                valid = data.compressed()
                if valid.size == 0:
                    return TerrainMetadata(
                        source_name="Local/Copernicus GeoTIFF DEM",
                        licence="Dataset-specific",
                        crs=str(src.crs or "EPSG:4326"),
                        acquisition_date=now_iso,
                        coverage_bbox=bbox,
                        status="unavailable",
                        detail="AOI does not overlap valid pixels in the configured GeoTIFF DEM.",
                    )

                res_x, _ = src.res
                approx_res_m = round(abs(float(res_x)) * 111_320.0, 2) if (src.crs and src.crs.is_geographic) else float(abs(res_x))
                return TerrainMetadata(
                    source_name="Copernicus DEM GeoTIFF (Rasterio)",
                    licence="Copernicus Data Licence",
                    resolution_m=approx_res_m,
                    crs=str(src.crs or "EPSG:4326"),
                    acquisition_date=now_iso,
                    coverage_bbox=bbox,
                    min_elevation_m=round(float(valid.min()), 2),
                    max_elevation_m=round(float(valid.max()), 2),
                    mean_elevation_m=round(float(valid.mean()), 2),
                    sample_count=int(valid.size),
                    status="available",
                    detail=f"Sampled {valid.size} elevation pixels via Rasterio.",
                )
        except Exception as exc:
            return TerrainMetadata(
                source_name="Copernicus DEM GeoTIFF (Rasterio)",
                licence="Copernicus Data Licence",
                acquisition_date=now_iso,
                coverage_bbox=bbox,
                status="unavailable",
                detail=f"Failed to read GeoTIFF DEM: {exc}",
            )


class OpenMeteoCopernicusDEMProvider(ElevationProvider):
    """Samples a 5x5 grid from Open-Meteo's Copernicus DEM GLO-90 endpoint."""

    def __init__(
        self,
        settings: Settings,
        cache: CacheService,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._settings = settings
        self._cache = cache
        self._http_client = http_client

    def acquire_terrain(self, bbox: list[float]) -> TerrainMetadata:
        now_iso = datetime.now(timezone.utc).isoformat()
        rounded = [round(c, 5) for c in bbox]
        cache_key = f"geotwin:elevation:copernicus90:{hashlib.sha256(str(rounded).encode()).hexdigest()}"
        cached = self._cache.get_json(cache_key)
        if cached is not None:
            return TerrainMetadata(**cached)

        min_lon, min_lat, max_lon, max_lat = rounded
        grid_n = 5
        lats: list[str] = []
        lons: list[str] = []
        for i in range(grid_n):
            lat = min_lat + (max_lat - min_lat) * (i / (grid_n - 1))
            for j in range(grid_n):
                lon = min_lon + (max_lon - min_lon) * (j / (grid_n - 1))
                lats.append(f"{lat:.5f}")
                lons.append(f"{lon:.5f}")

        params = {"latitude": ",".join(lats), "longitude": ",".join(lons)}
        try:
            if self._http_client is not None:
                resp = self._http_client.get(
                    self._settings.elevation_api_url,
                    params=params,
                    timeout=10.0,
                )
            else:
                with httpx.Client(timeout=10.0) as client:
                    resp = client.get(self._settings.elevation_api_url, params=params)
            resp.raise_for_status()
            elevations = resp.json().get("elevation", [])
            valid = [float(v) for v in elevations if v is not None]
            if not valid:
                return TerrainMetadata(
                    source_name="Copernicus DEM GLO-90 (Open-Meteo)",
                    licence="Copernicus Data Licence / CC-BY 4.0",
                    resolution_m=90.0,
                    crs="EPSG:4326",
                    acquisition_date=now_iso,
                    coverage_bbox=rounded,
                    status="unavailable",
                    detail="Elevation provider returned no valid samples.",
                )

            grid_matrix: Optional[list[list[float]]] = None
            if len(elevations) == grid_n * grid_n and all(v is not None for v in elevations):
                grid_matrix = [
                    [round(float(elevations[r * grid_n + c]), 2) for c in range(grid_n)]
                    for r in range(grid_n)
                ]

            meta = TerrainMetadata(
                source_name="Copernicus DEM GLO-90 (Open-Meteo)",
                licence="Copernicus Data Licence / CC-BY 4.0",
                resolution_m=90.0,
                crs="EPSG:4326",
                acquisition_date=now_iso,
                coverage_bbox=rounded,
                min_elevation_m=round(min(valid), 2),
                max_elevation_m=round(max(valid), 2),
                mean_elevation_m=round(sum(valid) / len(valid), 2),
                sample_count=len(valid),
                grid_elevations=grid_matrix,
                status="available",
                detail=f"Sampled {len(valid)} grid points at 90m resolution.",
            )
            self._cache.set_json(cache_key, meta.model_dump())
            return meta
        except Exception as exc:
            return TerrainMetadata(
                source_name="Copernicus DEM GLO-90 (Open-Meteo)",
                licence="Copernicus Data Licence / CC-BY 4.0",
                resolution_m=90.0,
                crs="EPSG:4326",
                acquisition_date=now_iso,
                coverage_bbox=rounded,
                status="unavailable",
                detail=f"Elevation acquisition unavailable: {exc}",
            )


def get_elevation_provider(settings: Settings, cache: CacheService) -> ElevationProvider:
    if settings.copernicus_dem_geotiff_path:
        return RasterioGeoTIFFProvider(settings.copernicus_dem_geotiff_path)
    return OpenMeteoCopernicusDEMProvider(settings, cache)

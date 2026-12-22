"""Geocoding and AOI boundary validation endpoints."""

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.services.cache_service import CacheService
from app.services.providers.aoi import AOIValidationError, AOIValidationResult, validate_bbox
from app.services.providers.geocoding import (
    GeocodingError,
    GeocodingSearchResponse,
    get_geocoding_provider,
)

router = APIRouter(prefix="/api/v1/geo", tags=["geo"])


class AOIValidateRequest(BaseModel):
    bbox: list[float] = Field(..., min_length=4, max_length=4, description="[minLon, minLat, maxLon, maxLat]")


class WalkingRouteRequest(BaseModel):
    start_lon: float = Field(..., ge=-180.0, le=180.0)
    start_lat: float = Field(..., ge=-90.0, le=90.0)
    end_lon: float = Field(..., ge=-180.0, le=180.0)
    end_lat: float = Field(..., ge=-90.0, le=90.0)
    profile: str = Field(default="foot")


class WalkingRouteResponse(BaseModel):
    provider: str
    distance_m: float
    time_ms: int
    coordinates: list[list[float]]  # [[lon, lat], ...]


@router.get("/geocode", response_model=GeocodingSearchResponse, summary="Search locations via configured geocoder")
def geocode_location(
    q: str = Query(..., min_length=2, max_length=250, description="Location name or address"),
    limit: int = Query(5, ge=1, le=10),
    settings: Settings = Depends(get_settings),
) -> GeocodingSearchResponse:
    cache = CacheService(settings)
    provider = get_geocoding_provider(settings, cache)
    try:
        return provider.search(q, limit=limit)
    except GeocodingError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/validate-aoi", response_model=AOIValidationResult, summary="Validate AOI bounding box and size limits")
def validate_aoi_extent(
    payload: AOIValidateRequest,
    settings: Settings = Depends(get_settings),
) -> AOIValidationResult:
    try:
        return validate_bbox(
            payload.bbox,
            min_area_km2=settings.min_aoi_area_km2,
            max_area_km2=settings.max_aoi_area_km2,
        )
    except AOIValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/route", response_model=WalkingRouteResponse, summary="Compute pedestrian route via GraphHopper")
def compute_walking_route(
    payload: WalkingRouteRequest,
    settings: Settings = Depends(get_settings),
) -> WalkingRouteResponse:
    """Proxy pedestrian routing through GraphHopper without exposing API keys to the browser."""
    if not settings.graphhopper_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GRAPHHOPPER_API_KEY is not configured on the backend.",
        )

    params = [
        ("point", f"{payload.start_lat},{payload.start_lon}"),
        ("point", f"{payload.end_lat},{payload.end_lon}"),
        ("profile", payload.profile),
        ("points_encoded", "false"),
        ("instructions", "false"),
        ("key", settings.graphhopper_api_key),
    ]
    try:
        with httpx.Client(timeout=settings.provider_timeout_seconds) as client:
            resp = client.get(f"{settings.graphhopper_base_url}/route", params=params)
        resp.raise_for_status()
        paths = resp.json().get("paths") or []
        if not paths:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No route found by GraphHopper.")
        best = paths[0]
        coords = best.get("points", {}).get("coordinates") or []
        return WalkingRouteResponse(
            provider="graphhopper",
            distance_m=round(float(best.get("distance", 0.0)), 1),
            time_ms=int(best.get("time", 0)),
            coordinates=[[float(c[0]), float(c[1])] for c in coords if len(c) >= 2],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"GraphHopper routing failed: {exc}") from exc

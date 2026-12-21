"""Geocoding and AOI boundary validation endpoints."""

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

"""Area of Interest (AOI) validation, CRS selection, and size guardrails."""

import math
from pydantic import BaseModel
from pyproj import CRS, Transformer
from shapely.geometry import box
from shapely.ops import transform


class AOIValidationError(ValueError):
    """Raised when a bounding box is invalid or exceeds configured limits."""


class AOIValidationResult(BaseModel):
    valid: bool
    bbox: list[float]
    area_km2: float
    centroid_lon: float
    centroid_lat: float
    utm_crs: str
    message: str


def select_utm_crs(lon: float, lat: float) -> str:
    """Select the appropriate WGS84 UTM EPSG code for a given lon/lat."""
    zone = int(math.floor((lon + 180.0) / 6.0) + 1)
    zone = max(1, min(60, zone))
    epsg = (32600 + zone) if lat >= 0 else (32700 + zone)
    return f"EPSG:{epsg}"


def validate_bbox(
    bbox: list[float],
    *,
    min_area_km2: float = 0.0001,
    max_area_km2: float = 25.0,
) -> AOIValidationResult:
    """Validate EPSG:4326 bounding box [minLon, minLat, maxLon, maxLat] and compute metric area."""
    if len(bbox) != 4:
        raise AOIValidationError("Bounding box must contain exactly 4 coordinates: [minLon, minLat, maxLon, maxLat].")

    min_lon, min_lat, max_lon, max_lat = bbox
    if not (-180.0 <= min_lon < max_lon <= 180.0):
        raise AOIValidationError("Longitude bounds must satisfy -180 <= minLon < maxLon <= 180.")
    if not (-90.0 <= min_lat < max_lat <= 90.0):
        raise AOIValidationError("Latitude bounds must satisfy -90 <= minLat < maxLat <= 90.")

    centroid_lon = (min_lon + max_lon) / 2.0
    centroid_lat = (min_lat + max_lat) / 2.0
    utm_crs = select_utm_crs(centroid_lon, centroid_lat)

    geom_wgs84 = box(min_lon, min_lat, max_lon, max_lat)
    transformer = Transformer.from_crs(CRS.from_epsg(4326), CRS.from_string(utm_crs), always_xy=True)
    geom_utm = transform(transformer.transform, geom_wgs84)
    area_km2 = round(geom_utm.area / 1_000_000.0, 6)

    if area_km2 < min_area_km2:
        raise AOIValidationError(
            f"Requested AOI area ({area_km2:.6f} km²) is smaller than minimum allowed ({min_area_km2} km²)."
        )
    if area_km2 > max_area_km2:
        raise AOIValidationError(
            f"Requested AOI area ({area_km2:.2f} km²) exceeds maximum allowed limit ({max_area_km2:.2f} km²)."
        )

    return AOIValidationResult(
        valid=True,
        bbox=[min_lon, min_lat, max_lon, max_lat],
        area_km2=area_km2,
        centroid_lon=round(centroid_lon, 6),
        centroid_lat=round(centroid_lat, 6),
        utm_crs=utm_crs,
        message=f"Valid AOI ({area_km2:.4f} km²) in {utm_crs}.",
    )

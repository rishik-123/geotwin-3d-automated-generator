"""Geocoding provider adapter architecture (Nominatim default + optional GraphHopper)."""

from abc import ABC, abstractmethod
import hashlib
import re
import time
from typing import Optional

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.services.cache_service import CacheService


class GeocodingError(RuntimeError):
    """Raised when geocoding fails or returns invalid data."""


class GeocodingCandidate(BaseModel):
    place_id: str
    display_name: str
    lat: float
    lon: float
    bbox: list[float]  # [minLon, minLat, maxLon, maxLat]
    category: Optional[str] = None
    place_type: Optional[str] = None
    importance: Optional[float] = None
    source_provider: str
    licence: str


class GeocodingSearchResponse(BaseModel):
    query: str
    provider: str
    cached: bool
    ambiguous: bool
    candidates: list[GeocodingCandidate]


class GeocodingProvider(ABC):
    """Abstract interface for geocoding providers."""

    @abstractmethod
    def search(self, query: str, limit: int = 5) -> GeocodingSearchResponse:
        raise NotImplementedError


def _ensure_locality_bbox(bbox: list[float], min_half_span_deg: float = 0.0022) -> list[float]:
    """Ensure the geocoded bounding box covers at least a ~500m x 500m locality around the center."""
    min_lon, min_lat, max_lon, max_lat = bbox
    half_lon = max((max_lon - min_lon) / 2.0, min_half_span_deg)
    half_lat = max((max_lat - min_lat) / 2.0, min_half_span_deg)
    c_lon = (min_lon + max_lon) / 2.0
    c_lat = (min_lat + max_lat) / 2.0
    return [
        round(c_lon - half_lon, 6),
        round(c_lat - half_lat, 6),
        round(c_lon + half_lon, 6),
        round(c_lat + half_lat, 6),
    ]


def _nominatim_bbox_to_wgs84(raw_bbox: Optional[list[str]], lat: float, lon: float) -> list[float]:
    """Convert Nominatim [south, north, west, east] to [minLon, minLat, maxLon, maxLat]."""
    if raw_bbox and len(raw_bbox) == 4:
        south, north, west, east = (float(x) for x in raw_bbox)
        if west < east and south < north:
            return _ensure_locality_bbox([west, south, east, north])
    delta = 0.0022
    return [round(lon - delta, 6), round(lat - delta, 6), round(lon + delta, 6), round(lat + delta, 6)]


class NominatimGeocodingProvider(GeocodingProvider):
    """Compliant OpenStreetMap Nominatim geocoding adapter with Redis caching and rate limiting."""

    def __init__(
        self,
        settings: Settings,
        cache: CacheService,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._settings = settings
        self._cache = cache
        self._http_client = http_client

    def search(self, query: str, limit: int = 5) -> GeocodingSearchResponse:
        cleaned = query.strip()
        if len(cleaned) < 2:
            raise GeocodingError("Location query must be at least 2 characters.")

        cache_key = f"geotwin:geocode:nominatim:v2:{hashlib.sha256(f'{cleaned.lower()}:{limit}'.encode()).hexdigest()}"
        cached_data = self._cache.get_json(cache_key)
        if cached_data is not None:
            candidates = [GeocodingCandidate(**c) for c in cached_data]
            return GeocodingSearchResponse(
                query=cleaned,
                provider="nominatim",
                cached=True,
                ambiguous=len(candidates) > 1,
                candidates=candidates,
            )

        params = {
            "q": cleaned,
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": min(max(limit, 1), 10),
        }
        headers = {
            "User-Agent": self._settings.nominatim_user_agent,
            "Accept": "application/json",
        }

        last_exc: Optional[Exception] = None
        for attempt in range(self._settings.provider_max_retries + 1):
            self._cache.enforce_rate_limit("nominatim", min_interval_seconds=1.05)
            try:
                if self._http_client is not None:
                    resp = self._http_client.get(
                        f"{self._settings.nominatim_base_url}/search",
                        params=params,
                        headers=headers,
                        timeout=self._settings.provider_timeout_seconds,
                    )
                else:
                    with httpx.Client(timeout=self._settings.provider_timeout_seconds) as client:
                        resp = client.get(
                            f"{self._settings.nominatim_base_url}/search",
                            params=params,
                            headers=headers,
                        )

                if resp.status_code in (429, 502, 503, 504):
                    raise GeocodingError(f"Nominatim temporary HTTP {resp.status_code}")
                resp.raise_for_status()
                raw_items = resp.json()
                if not isinstance(raw_items, list):
                    raise GeocodingError("Unexpected Nominatim response format.")

                candidates: list[GeocodingCandidate] = []
                for item in raw_items:
                    lat = float(item["lat"])
                    lon = float(item["lon"])
                    bbox = _nominatim_bbox_to_wgs84(item.get("boundingbox"), lat, lon)
                    candidates.append(
                        GeocodingCandidate(
                            place_id=str(item.get("place_id", "")),
                            display_name=str(item.get("display_name", cleaned)),
                            lat=lat,
                            lon=lon,
                            bbox=bbox,
                            category=item.get("category"),
                            place_type=item.get("type"),
                            importance=float(item["importance"]) if item.get("importance") is not None else None,
                            source_provider="osm_nominatim",
                            licence="ODbL-1.0 (© OpenStreetMap contributors)",
                        )
                    )

                self._cache.set_json(cache_key, [c.model_dump() for c in candidates])
                return GeocodingSearchResponse(
                    query=cleaned,
                    provider="nominatim",
                    cached=False,
                    ambiguous=len(candidates) > 1,
                    candidates=candidates,
                )
            except (httpx.TimeoutException, httpx.HTTPError, GeocodingError, KeyError, ValueError) as exc:
                last_exc = exc
                if attempt < self._settings.provider_max_retries:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise GeocodingError(f"Nominatim geocoding failed: {exc}") from exc

        raise GeocodingError(f"Nominatim geocoding failed: {last_exc}")


class GraphHopperGeocodingProvider(GeocodingProvider):
    """Optional GraphHopper geocoding adapter (requires GRAPHHOPPER_API_KEY in backend env)."""

    def __init__(
        self,
        settings: Settings,
        cache: CacheService,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._settings = settings
        self._cache = cache
        self._http_client = http_client

    def search(self, query: str, limit: int = 5) -> GeocodingSearchResponse:
        if not self._settings.graphhopper_api_key:
            raise GeocodingError("GRAPHHOPPER_API_KEY is not configured in backend environment.")
        cleaned = query.strip()
        if len(cleaned) < 2:
            raise GeocodingError("Location query must be at least 2 characters.")

        cache_key = f"geotwin:geocode:graphhopper:v2:{hashlib.sha256(f'{cleaned.lower()}:{limit}'.encode()).hexdigest()}"
        cached_data = self._cache.get_json(cache_key)
        if cached_data is not None:
            candidates = [GeocodingCandidate(**c) for c in cached_data]
            return GeocodingSearchResponse(
                query=cleaned,
                provider="graphhopper",
                cached=True,
                ambiguous=len(candidates) > 1,
                candidates=candidates,
            )

        params = {
            "q": cleaned,
            "limit": min(max(limit, 1), 10),
            "key": self._settings.graphhopper_api_key,
        }
        try:
            if self._http_client is not None:
                resp = self._http_client.get(
                    f"{self._settings.graphhopper_base_url}/geocode",
                    params=params,
                    timeout=self._settings.provider_timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self._settings.provider_timeout_seconds) as client:
                    resp = client.get(f"{self._settings.graphhopper_base_url}/geocode", params=params)
            resp.raise_for_status()
            hits = resp.json().get("hits", [])
            candidates: list[GeocodingCandidate] = []
            for hit in hits:
                pt = hit.get("point", {})
                lat = float(pt["lat"])
                lon = float(pt["lng"])
                extent = hit.get("extent")
                if extent and len(extent) == 4:
                    bbox = _ensure_locality_bbox([float(extent[0]), float(extent[1]), float(extent[2]), float(extent[3])])
                else:
                    bbox = _ensure_locality_bbox([lon - 0.0032, lat - 0.0032, lon + 0.0032, lat + 0.0032])
                label_parts = [hit.get("name"), hit.get("city"), hit.get("country")]
                display = ", ".join(str(p) for p in label_parts if p) or cleaned
                candidates.append(
                    GeocodingCandidate(
                        place_id=str(hit.get("osm_id", f"{lat},{lon}")),
                        display_name=display,
                        lat=lat,
                        lon=lon,
                        bbox=bbox,
                        category=hit.get("osm_key"),
                        place_type=hit.get("osm_value"),
                        source_provider="graphhopper",
                        licence="GraphHopper Geocoding API / OSM ODbL",
                    )
                )
            self._cache.set_json(cache_key, [c.model_dump() for c in candidates])
            return GeocodingSearchResponse(
                query=cleaned,
                provider="graphhopper",
                cached=False,
                ambiguous=len(candidates) > 1,
                candidates=candidates,
            )
        except Exception as exc:
            raise GeocodingError(f"GraphHopper geocoding failed: {exc}") from exc


_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*$")


def _try_parse_coordinates(query: str) -> Optional[GeocodingSearchResponse]:
    """Allow direct 'lat, lon' coordinate searches anywhere on Earth."""
    m = _COORD_RE.match(query)
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    bbox = _ensure_locality_bbox([lon - 0.0022, lat - 0.0022, lon + 0.0022, lat + 0.0022])
    return GeocodingSearchResponse(
        query=query.strip(),
        provider="coordinates",
        cached=False,
        ambiguous=False,
        candidates=[
            GeocodingCandidate(
                place_id=f"coord:{lat:.6f},{lon:.6f}",
                display_name=f"Coordinates ({lat:.5f}, {lon:.5f})",
                lat=lat,
                lon=lon,
                bbox=bbox,
                category="coordinates",
                place_type="point",
                source_provider="direct_coordinates",
                licence="User-supplied coordinates",
            )
        ],
    )


def _build_relaxed_queries(query: str) -> list[str]:
    """
    Generate normalized and progressively relaxed sub-queries when an exact
    building/company name (e.g. '72Corp,saki naka,andheri east') returns 0 hits.
    """
    variants: list[str] = []
    # Split digit-letter / camelCase boundaries and normalize comma spacing
    spaced = re.sub(r"(\d)([A-Za-z])", r"\1 \2", query)
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", spaced)
    spaced = re.sub(r"\s*,\s*", ", ", spaced).strip(" ,")
    if spaced and spaced.lower() != query.strip().lower():
        variants.append(spaced)

    base = spaced or query.strip()
    parts = [p.strip() for p in base.split(",") if p.strip()]
    for i in range(1, len(parts)):
        sub = ", ".join(parts[i:])
        if len(sub) >= 3 and sub not in variants:
            variants.append(sub)

    if len(parts) == 1:
        words = base.split()
        for i in range(1, min(len(words), 4)):
            sub = " ".join(words[i:])
            if len(sub) >= 3 and sub not in variants:
                variants.append(sub)
    return variants[:5]


class ResilientGeocodingProvider(GeocodingProvider):
    """
    Multi-provider geocoder with automatic fallback (Nominatim <-> GraphHopper)
    and progressive query relaxation so partial/unmapped building names still resolve
    their surrounding street/locality anywhere on Earth.
    """

    def __init__(self, settings: Settings, cache: CacheService) -> None:
        self._settings = settings
        self._cache = cache
        self._nominatim = NominatimGeocodingProvider(settings, cache)
        self._graphhopper = (
            GraphHopperGeocodingProvider(settings, cache) if settings.graphhopper_api_key else None
        )

    def _providers_in_order(self) -> list[GeocodingProvider]:
        if self._settings.geocoding_provider.lower() == "graphhopper" and self._graphhopper is not None:
            return [p for p in (self._graphhopper, self._nominatim) if p is not None]
        return [p for p in (self._nominatim, self._graphhopper) if p is not None]

    def search(self, query: str, limit: int = 5) -> GeocodingSearchResponse:
        cleaned = query.strip()
        if len(cleaned) < 2:
            raise GeocodingError("Location query must be at least 2 characters.")

        coord_hit = _try_parse_coordinates(cleaned)
        if coord_hit is not None:
            return coord_hit

        providers = self._providers_in_order()
        last_err: Optional[Exception] = None

        # 1. Try exact query across configured providers
        for prov in providers:
            try:
                res = prov.search(cleaned, limit=limit)
                if res.candidates:
                    return res
            except GeocodingError as exc:
                last_err = exc

        # 2. Progressive relaxation across providers
        for relaxed in _build_relaxed_queries(cleaned):
            for prov in providers:
                try:
                    res = prov.search(relaxed, limit=limit)
                    if res.candidates:
                        return GeocodingSearchResponse(
                            query=cleaned,
                            provider=res.provider,
                            cached=res.cached,
                            ambiguous=len(res.candidates) > 1,
                            candidates=res.candidates,
                        )
                except GeocodingError as exc:
                    last_err = exc

        if last_err is not None and not any(isinstance(p, NominatimGeocodingProvider) for p in providers):
            raise last_err

        return GeocodingSearchResponse(
            query=cleaned,
            provider=providers[0].__class__.__name__.lower().replace("geocodingprovider", ""),
            cached=False,
            ambiguous=False,
            candidates=[],
        )


def get_geocoding_provider(settings: Settings, cache: CacheService) -> GeocodingProvider:
    return ResilientGeocodingProvider(settings, cache)

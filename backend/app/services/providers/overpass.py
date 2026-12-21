"""OpenStreetMap Overpass API provider adapter with caching, mirror failover, and deduplication."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import hashlib
import re
import time
from typing import Any, Optional

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.services.cache_service import CacheService


class OverpassError(RuntimeError):
    """Raised when Overpass data acquisition fails or violates safety limits."""


class OSMRawResult(BaseModel):
    bbox: list[float]
    elements: list[dict[str, Any]]
    cached: bool
    retrieved_at: str
    source_provider: str = "osm_overpass"
    licence: str = "ODbL-1.0 (© OpenStreetMap contributors)"


class OSMProvider(ABC):
    """Abstract interface for OpenStreetMap data providers."""

    @abstractmethod
    def fetch_area_features(self, bbox: list[float]) -> OSMRawResult:
        raise NotImplementedError


_HEIGHT_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:m|meters|metres)?\s*$", re.IGNORECASE)


def parse_height_meters(raw_height: Any) -> Optional[float]:
    """Parse an OSM height tag into meters if valid, else None."""
    if raw_height is None:
        return None
    if isinstance(raw_height, (int, float)):
        val = float(raw_height)
        return val if 0.5 <= val <= 1000.0 else None
    match = _HEIGHT_RE.match(str(raw_height))
    if not match:
        return None
    val = float(match.group(1))
    return val if 0.5 <= val <= 1000.0 else None


def parse_levels(raw_levels: Any) -> Optional[float]:
    """Parse OSM building:levels into a positive float if valid, else None."""
    if raw_levels is None:
        return None
    try:
        val = float(str(raw_levels).strip())
        return val if 0.5 <= val <= 200.0 else None
    except ValueError:
        return None


def build_overpass_query(bbox: list[float], timeout_seconds: int = 25) -> str:
    """Build Overpass QL query for full locality: buildings, stadiums, roads/paths, water, parks, POIs, and trees."""
    min_lon, min_lat, max_lon, max_lat = bbox
    bbox_str = f"{min_lat},{min_lon},{max_lat},{max_lon}"
    return (
        f"[out:json][timeout:{timeout_seconds}];\n"
        f"(\n"
        f'  way["building"]({bbox_str});\n'
        f'  relation["building"]({bbox_str});\n'
        f'  way["building:part"]({bbox_str});\n'
        f'  way["leisure"="stadium"]({bbox_str});\n'
        f'  relation["leisure"="stadium"]({bbox_str});\n'
        f'  way["leisure"="sports_centre"]({bbox_str});\n'
        f'  way["amenity"="place_of_worship"]({bbox_str});\n'
        f'  way["amenity"="hospital"]({bbox_str});\n'
        f'  way["highway"]({bbox_str});\n'
        f'  way["natural"="water"]({bbox_str});\n'
        f'  way["waterway"]({bbox_str});\n'
        f'  way["leisure"="park"]({bbox_str});\n'
        f'  way["landuse"="park"]({bbox_str});\n'
        f'  way["landuse"="grass"]({bbox_str});\n'
        f'  node["amenity"="hospital"]({bbox_str});\n'
        f'  node["amenity"="clinic"]({bbox_str});\n'
        f'  node["amenity"="place_of_worship"]({bbox_str});\n'
        f'  node["amenity"="school"]({bbox_str});\n'
        f'  node["leisure"="stadium"]({bbox_str});\n'
        f'  node["tourism"]({bbox_str});\n'
        f'  node["natural"="tree"]({bbox_str});\n'
        f");\n"
        f"out geom;\n"
    )


def deduplicate_osm_elements(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicate OSM elements by (type, id) while preserving order."""
    seen: set[tuple[str, int]] = set()
    unique: list[dict[str, Any]] = []
    for el in elements:
        el_type = str(el.get("type", ""))
        el_id = el.get("id")
        if not el_type or el_id is None:
            continue
        key = (el_type, int(el_id))
        if key in seen:
            continue
        seen.add(key)
        unique.append(el)
    return unique


class OverpassOSMProvider(OSMProvider):
    """Overpass API adapter with timeout, backoff retry, mirror failover, rate limiting, and Redis cache."""

    def __init__(
        self,
        settings: Settings,
        cache: CacheService,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._settings = settings
        self._cache = cache
        self._http_client = http_client

    def fetch_area_features(self, bbox: list[float]) -> OSMRawResult:
        rounded_bbox = [round(c, 6) for c in bbox]
        cache_key = f"geotwin:overpass:v3:{hashlib.sha256(str(rounded_bbox).encode()).hexdigest()}"
        cached_payload = self._cache.get_json(cache_key)
        if cached_payload is not None:
            return OSMRawResult(
                bbox=rounded_bbox,
                elements=cached_payload["elements"],
                cached=True,
                retrieved_at=cached_payload["retrieved_at"],
            )

        query = build_overpass_query(rounded_bbox, timeout_seconds=int(self._settings.provider_timeout_seconds))
        headers = {
            "User-Agent": self._settings.nominatim_user_agent,
            "Accept": "application/json",
        }
        endpoints = (
            [self._settings.overpass_base_url]
            if self._http_client is not None
            else self._settings.overpass_endpoints
        )
        last_exc: Optional[Exception] = None

        for endpoint in endpoints:
            for attempt in range(self._settings.provider_max_retries + 1):
                self._cache.enforce_rate_limit("overpass", min_interval_seconds=1.1)
                try:
                    if self._http_client is not None:
                        resp = self._http_client.post(
                            endpoint,
                            data={"data": query},
                            headers=headers,
                            timeout=self._settings.provider_timeout_seconds,
                        )
                    else:
                        with httpx.Client(timeout=self._settings.provider_timeout_seconds) as client:
                            resp = client.post(endpoint, data={"data": query}, headers=headers)

                    if resp.status_code in (429, 502, 503, 504):
                        raise OverpassError(f"Overpass temporary HTTP {resp.status_code} ({endpoint})")
                    resp.raise_for_status()

                    try:
                        data = resp.json()
                    except ValueError as exc:
                        raise OverpassError(f"Overpass returned non-JSON response (HTTP {resp.status_code}).") from exc
                    if not isinstance(data, dict) or "elements" not in data or not isinstance(data["elements"], list):
                        raise OverpassError("Invalid Overpass response: missing 'elements' list.")

                    if len(data["elements"]) > self._settings.max_overpass_elements:
                        raise OverpassError(
                            f"Overpass response exceeded element limit ({len(data['elements'])} > "
                            f"{self._settings.max_overpass_elements}). Reduce the AOI boundary."
                        )

                    unique_elements = deduplicate_osm_elements(data["elements"])
                    retrieved_at = datetime.now(timezone.utc).isoformat()
                    self._cache.set_json(
                        cache_key,
                        {"elements": unique_elements, "retrieved_at": retrieved_at},
                    )
                    return OSMRawResult(
                        bbox=rounded_bbox,
                        elements=unique_elements,
                        cached=False,
                        retrieved_at=retrieved_at,
                    )
                except (httpx.TimeoutException, httpx.HTTPError, OverpassError, ValueError) as exc:
                    last_exc = exc
                    if attempt < 1 and len(endpoints) > 1:
                        time.sleep(0.75)
                        continue
                    if len(endpoints) > 1:
                        break
                    if attempt < self._settings.provider_max_retries:
                        time.sleep(0.75 * (2**attempt))
                        continue

        raise OverpassError(f"Overpass API acquisition failed: {last_exc}")

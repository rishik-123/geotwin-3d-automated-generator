"""Overture Maps GeoParquet provider using DuckDB HTTPFS and Spatial extensions."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import gc
import hashlib
import json
import logging
import time
from typing import Any, Callable, Optional

import duckdb
import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.services.cache_service import CacheService

logger = logging.getLogger(__name__)


class OvertureError(RuntimeError):
    """Raised when Overture Maps remote query or extension initialization fails."""


class OvertureRawResult(BaseModel):
    """Raw AOI query result from Overture Maps GeoParquet."""

    bbox: list[float]
    release_version: str
    buildings: list[dict[str, Any]] = Field(default_factory=list)
    building_parts: list[dict[str, Any]] = Field(default_factory=list)
    cached: bool = False
    retrieved_at: str
    query_duration_ms: float = 0.0
    source_provider: str = "overture_maps"
    licence: str = "CDLA-Permissive-2.0 / ODbL-1.0 (© Overture Maps Foundation)"


class OvertureProvider(ABC):
    """Abstract interface for Overture Maps building data providers."""

    @abstractmethod
    def fetch_area_buildings(self, bbox: list[float]) -> OvertureRawResult:
        raise NotImplementedError


def _bbox_to_wkt_polygon(bbox: list[float]) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    return (
        f"POLYGON(({min_lon} {min_lat}, {max_lon} {min_lat}, "
        f"{max_lon} {max_lat}, {min_lon} {max_lat}, {min_lon} {min_lat}))"
    )


def _normalize_sources(raw_sources: Any) -> list[dict[str, Any]]:
    """Convert DuckDB struct-list sources into JSON-serializable dicts."""
    if not raw_sources or not isinstance(raw_sources, (list, tuple)):
        return []
    cleaned: list[dict[str, Any]] = []
    for item in raw_sources:
        if isinstance(item, dict):
            conf = item.get("confidence")
            cleaned.append(
                {
                    "dataset": item.get("dataset"),
                    "record_id": item.get("record_id"),
                    "confidence": float(conf) if conf is not None else None,
                    "license": item.get("license"),
                }
            )
    return cleaned


def _row_to_building_dict(row: tuple[Any, ...], columns: list[str]) -> dict[str, Any]:
    """Map a DuckDB result row to a clean, JSON-serializable Overture building dict."""
    record = dict(zip(columns, row))
    geojson_raw = record.pop("geojson", None)
    geometry = json.loads(geojson_raw) if isinstance(geojson_raw, str) else geojson_raw
    return {
        "id": str(record.get("id") or ""),
        "building_id": str(record["building_id"]) if record.get("building_id") else None,
        "name": record.get("name"),
        "height": float(record["height"]) if record.get("height") is not None else None,
        "min_height": float(record["min_height"]) if record.get("min_height") is not None else None,
        "is_underground": bool(record["is_underground"]) if record.get("is_underground") is not None else False,
        "num_floors": int(record["num_floors"]) if record.get("num_floors") is not None else None,
        "num_floors_underground": (
            int(record["num_floors_underground"]) if record.get("num_floors_underground") is not None else None
        ),
        "min_floor": int(record["min_floor"]) if record.get("min_floor") is not None else None,
        "subtype": record.get("subtype"),
        "building_class": record.get("building_class"),
        "facade_color": record.get("facade_color"),
        "facade_material": record.get("facade_material"),
        "roof_material": record.get("roof_material"),
        "roof_shape": record.get("roof_shape"),
        "roof_direction": float(record["roof_direction"]) if record.get("roof_direction") is not None else None,
        "roof_orientation": record.get("roof_orientation"),
        "roof_color": record.get("roof_color"),
        "roof_height": float(record["roof_height"]) if record.get("roof_height") is not None else None,
        "has_parts": bool(record["has_parts"]) if record.get("has_parts") is not None else False,
        "sources": _normalize_sources(record.get("sources")),
        "geometry": geometry,
    }


def _load_duckdb_extensions(con: duckdb.DuckDBPyConnection, *, allow_install: bool = True) -> None:
    """Load spatial and httpfs extensions, installing them only if missing and allowed."""
    for ext in ("spatial", "httpfs"):
        try:
            con.execute(f"LOAD {ext};")
        except duckdb.Error as load_exc:
            if not allow_install:
                raise OvertureError(f"DuckDB extension '{ext}' could not be loaded: {load_exc}") from load_exc
            try:
                con.execute(f"INSTALL {ext}; LOAD {ext};")
            except duckdb.Error as install_exc:
                raise OvertureError(
                    f"DuckDB extension '{ext}' unavailable and install failed: {install_exc}"
                ) from install_exc


class OvertureMapsProvider(OvertureProvider):
    """Queries Overture Maps GeoParquet remotely via DuckDB HTTPFS + Spatial with AOI pushdown."""

    def __init__(
        self,
        settings: Settings,
        cache: CacheService,
        *,
        http_client: Optional[httpx.Client] = None,
        connection_factory: Optional[Callable[[], duckdb.DuckDBPyConnection]] = None,
        parquet_uri_builder: Optional[Callable[[str, str], str]] = None,
    ) -> None:
        self._settings = settings
        self._cache = cache
        self._http_client = http_client
        self._connection_factory = connection_factory or (lambda: duckdb.connect(":memory:"))
        self._parquet_uri_builder = parquet_uri_builder

    def resolve_release(self) -> str:
        """Resolve the latest Overture release from STAC catalog (cached), falling back to configured release."""
        if not self._settings.overture_auto_discover_release:
            return self._settings.overture_release

        cache_key = "geotwin:overture:latest_release"
        cached = self._cache.get_json(cache_key)
        if isinstance(cached, dict) and cached.get("release"):
            return str(cached["release"])

        try:
            if self._http_client is not None:
                resp = self._http_client.get(
                    self._settings.overture_stac_catalog_url,
                    timeout=min(10.0, self._settings.provider_timeout_seconds),
                )
            else:
                with httpx.Client(timeout=min(10.0, self._settings.provider_timeout_seconds)) as client:
                    resp = client.get(self._settings.overture_stac_catalog_url)
            resp.raise_for_status()
            catalog = resp.json()
            latest = catalog.get("latest")
            if isinstance(latest, str) and latest.strip():
                release = latest.strip()
                self._cache.set_json(cache_key, {"release": release})
                return release
        except Exception as exc:
            logger.warning("Overture STAC release discovery failed, using default '%s': %s", self._settings.overture_release, exc)

        return self._settings.overture_release

    def _build_parquet_uri(self, release: str, feature_type: str) -> str:
        if self._parquet_uri_builder is not None:
            return self._parquet_uri_builder(release, feature_type)
        return (
            f"s3://{self._settings.overture_s3_bucket}/release/{release}"
            f"/theme=buildings/type={feature_type}/*.parquet"
        )

    def fetch_area_buildings(self, bbox: list[float]) -> OvertureRawResult:
        """Fetch Overture buildings and building parts intersecting the given [min_lon, min_lat, max_lon, max_lat] AOI."""
        rounded_bbox = [round(float(c), 6) for c in bbox]
        release = self.resolve_release()
        cache_key = (
            f"geotwin:overture:v1:{release}:"
            f"{hashlib.sha256(str(rounded_bbox).encode()).hexdigest()}"
        )
        cached_payload = self._cache.get_json(cache_key)
        if isinstance(cached_payload, dict) and "buildings" in cached_payload:
            return OvertureRawResult(
                bbox=rounded_bbox,
                release_version=str(cached_payload.get("release_version", release)),
                buildings=cached_payload["buildings"],
                building_parts=cached_payload.get("building_parts", []),
                cached=True,
                retrieved_at=str(cached_payload.get("retrieved_at", "")),
                query_duration_ms=0.0,
            )

        min_lon, min_lat, max_lon, max_lat = rounded_bbox
        aoi_wkt = _bbox_to_wkt_polygon(rounded_bbox)
        building_uri = self._build_parquet_uri(release, "building")
        parts_uri = self._build_parquet_uri(release, "building_part")

        t0 = time.monotonic()
        con: Optional[duckdb.DuckDBPyConnection] = None
        try:
            con = self._connection_factory()
            _load_duckdb_extensions(con, allow_install=True)
            if self._parquet_uri_builder is None:
                con.execute(f"SET s3_region = '{self._settings.overture_s3_region}';")
                con.execute(f"SET memory_limit = '{self._settings.overture_memory_limit}';")
                con.execute(f"SET threads = {int(self._settings.overture_threads)};")
                con.execute("SET preserve_insertion_order = false;")
                timeout_ms = max(5000, int(self._settings.overture_query_timeout_seconds * 1000))
                con.execute(f"SET http_timeout = {timeout_ms};")

            building_sql = f"""
                SELECT
                    id,
                    NULL AS building_id,
                    names.primary AS name,
                    height,
                    min_height,
                    is_underground,
                    num_floors,
                    num_floors_underground,
                    min_floor,
                    subtype,
                    class AS building_class,
                    facade_color,
                    facade_material,
                    roof_material,
                    roof_shape,
                    roof_direction,
                    roof_orientation,
                    roof_color,
                    roof_height,
                    has_parts,
                    sources,
                    ST_AsGeoJSON(geometry) AS geojson
                FROM read_parquet(?, hive_partitioning=1)
                WHERE bbox.xmin <= ?
                  AND bbox.xmax >= ?
                  AND bbox.ymin <= ?
                  AND bbox.ymax >= ?
                  AND (is_underground IS NULL OR NOT is_underground)
                  AND ST_Intersects(geometry, ST_GeomFromText(?))
                LIMIT ?
            """
            cur = con.execute(
                building_sql,
                [
                    building_uri,
                    max_lon,
                    min_lon,
                    max_lat,
                    min_lat,
                    aoi_wkt,
                    int(self._settings.overture_max_buildings),
                ],
            )
            b_cols = [desc[0] for desc in cur.description]
            buildings = [_row_to_building_dict(row, b_cols) for row in cur.fetchall()]

            building_parts: list[dict[str, Any]] = []
            if self._settings.overture_fetch_building_parts and any(b.get("has_parts") for b in buildings):
                parts_sql = """
                    SELECT
                        id,
                        building_id,
                        names.primary AS name,
                        height,
                        min_height,
                        is_underground,
                        num_floors,
                        num_floors_underground,
                        min_floor,
                        NULL AS subtype,
                        NULL AS building_class,
                        facade_color,
                        facade_material,
                        roof_material,
                        roof_shape,
                        roof_direction,
                        roof_orientation,
                        roof_color,
                        roof_height,
                        FALSE AS has_parts,
                        sources,
                        ST_AsGeoJSON(geometry) AS geojson
                    FROM read_parquet(?, hive_partitioning=1)
                    WHERE bbox.xmin <= ?
                      AND bbox.xmax >= ?
                      AND bbox.ymin <= ?
                      AND bbox.ymax >= ?
                      AND (is_underground IS NULL OR NOT is_underground)
                      AND ST_Intersects(geometry, ST_GeomFromText(?))
                    LIMIT ?
                """
                p_cur = con.execute(
                    parts_sql,
                    [
                        parts_uri,
                        max_lon,
                        min_lon,
                        max_lat,
                        min_lat,
                        aoi_wkt,
                        int(self._settings.overture_max_buildings) * 4,
                    ],
                )
                p_cols = [desc[0] for desc in p_cur.description]
                building_parts = [_row_to_building_dict(row, p_cols) for row in p_cur.fetchall()]

        except OvertureError:
            raise
        except Exception as exc:
            raise OvertureError(f"Overture Maps query failed for release '{release}': {exc}") from exc
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
            gc.collect()

        duration_ms = round((time.monotonic() - t0) * 1000.0, 2)
        retrieved_at = datetime.now(timezone.utc).isoformat()
        logger.info(
            "Overture Maps (%s) returned %d buildings and %d parts in %.1f ms for bbox %s",
            release,
            len(buildings),
            len(building_parts),
            duration_ms,
            rounded_bbox,
        )

        self._cache.set_json(
            cache_key,
            {
                "release_version": release,
                "buildings": buildings,
                "building_parts": building_parts,
                "retrieved_at": retrieved_at,
            },
        )
        return OvertureRawResult(
            bbox=rounded_bbox,
            release_version=release,
            buildings=buildings,
            building_parts=building_parts,
            cached=False,
            retrieved_at=retrieved_at,
            query_duration_ms=duration_ms,
        )

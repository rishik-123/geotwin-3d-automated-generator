"""Unified geographic data model with Shapely & GeoPandas validation."""

from typing import Any, Optional

import geopandas as gpd
from pydantic import BaseModel, Field
from shapely.geometry import LineString, Polygon, mapping, shape
from shapely.validation import make_valid

from app.services.providers.elevation import TerrainMetadata
from app.services.providers.overpass import parse_height_meters, parse_levels

PEDESTRIAN_HIGHWAYS = {"footway", "pedestrian", "path", "steps", "cycleway", "bridleway", "living_street"}


class GeoJSONValidationError(ValueError):
    """Raised when input GeoJSON is malformed or unsupported."""


class ValidationStats(BaseModel):
    raw_elements: int = 0
    buildings_count: int = 0
    buildings_with_known_heights: int = 0
    buildings_with_estimated_heights: int = 0
    buildings_missing_heights: int = 0
    roads_count: int = 0
    pedestrian_paths_count: int = 0
    total_road_length_m: float = 0.0
    water_count: int = 0
    parks_count: int = 0
    pois_count: int = 0
    trees_count: int = 0
    geometries_repaired: int = 0
    geometries_dropped: int = 0


class UnifiedGeographicDataset(BaseModel):
    aoi_bbox: list[float]
    original_crs: str = "EPSG:4326"
    normalized_crs: str
    buildings: dict[str, Any] = Field(default_factory=lambda: {"type": "FeatureCollection", "features": []})
    roads: dict[str, Any] = Field(default_factory=lambda: {"type": "FeatureCollection", "features": []})
    open_spaces: dict[str, Any] = Field(default_factory=lambda: {"type": "FeatureCollection", "features": []})
    pois: dict[str, Any] = Field(default_factory=lambda: {"type": "FeatureCollection", "features": []})
    terrain: Optional[TerrainMetadata] = None
    validation_stats: ValidationStats = Field(default_factory=ValidationStats)


def validate_geojson_collection(raw: Any) -> dict[str, Any]:
    """Validate that a GeoJSON payload is a valid FeatureCollection or Feature with valid geometries."""
    if not isinstance(raw, dict):
        raise GeoJSONValidationError("GeoJSON payload must be a JSON object.")

    gtype = raw.get("type")
    if gtype == "Feature":
        features = [raw]
    elif gtype == "FeatureCollection":
        features = raw.get("features")
        if not isinstance(features, list):
            raise GeoJSONValidationError("GeoJSON FeatureCollection must contain a 'features' list.")
    else:
        raise GeoJSONValidationError("GeoJSON must have type 'FeatureCollection' or 'Feature'.")

    validated_features: list[dict[str, Any]] = []
    for idx, feat in enumerate(features):
        if not isinstance(feat, dict) or feat.get("type") != "Feature":
            raise GeoJSONValidationError(f"Invalid Feature object at index {idx}.")
        geom_raw = feat.get("geometry")
        if not isinstance(geom_raw, dict):
            raise GeoJSONValidationError(f"Missing geometry in Feature at index {idx}.")
        try:
            geom = shape(geom_raw)
        except Exception as exc:
            raise GeoJSONValidationError(f"Unparseable geometry at index {idx}: {exc}") from exc
        if geom.is_empty:
            raise GeoJSONValidationError(f"Empty geometry at index {idx}.")
        if not geom.is_valid:
            geom = make_valid(geom)
        validated_features.append(
            {
                "type": "Feature",
                "geometry": mapping(geom),
                "properties": feat.get("properties") or {},
            }
        )

    return {"type": "FeatureCollection", "features": validated_features}


def _coords_from_osm_geometry(geom_list: list[dict[str, Any]]) -> list[tuple[float, float]]:
    return [(float(pt["lon"]), float(pt["lat"])) for pt in geom_list if "lon" in pt and "lat" in pt]


def _extract_polygon_from_element(el: dict[str, Any]) -> Optional[Polygon]:
    if el.get("type") == "way" and isinstance(el.get("geometry"), list):
        coords = _coords_from_osm_geometry(el["geometry"])
        if len(coords) < 3:
            return None
        if coords[0] != coords[-1]:
            coords.append(coords[0])
        if len(coords) < 4:
            return None
        return Polygon(coords)
    if el.get("type") == "relation" and isinstance(el.get("members"), list):
        for member in el["members"]:
            if member.get("role") == "outer" and isinstance(member.get("geometry"), list):
                coords = _coords_from_osm_geometry(member["geometry"])
                if len(coords) >= 3:
                    if coords[0] != coords[-1]:
                        coords.append(coords[0])
                    if len(coords) >= 4:
                        return Polygon(coords)
    return None


def _compute_metric_measures(features: list[dict[str, Any]], normalized_crs: str, measure_type: str) -> list[dict[str, Any]]:
    """Use GeoPandas to validate and compute metric area_m2 or length_m in normalized UTM CRS."""
    if not features:
        return []
    gdf = gpd.GeoDataFrame.from_features(features, crs="EPSG:4326")
    gdf_metric = gdf.to_crs(normalized_crs)
    if measure_type == "area":
        areas = gdf_metric.geometry.area
        for idx, feat in enumerate(features):
            feat["properties"]["area_m2"] = round(float(areas.iloc[idx]), 2)
    elif measure_type == "length":
        lengths = gdf_metric.geometry.length
        for idx, feat in enumerate(features):
            feat["properties"]["length_m"] = round(float(lengths.iloc[idx]), 2)
    return features


def build_unified_dataset(
    *,
    aoi_bbox: list[float],
    normalized_crs: str,
    osm_elements: list[dict[str, Any]],
    retrieved_at: str,
    terrain: Optional[TerrainMetadata] = None,
) -> UnifiedGeographicDataset:
    """Transform raw OSM Overpass elements into a validated, CRS-normalized UnifiedGeographicDataset."""
    stats = ValidationStats(raw_elements=len(osm_elements))
    building_features: list[dict[str, Any]] = []
    road_features: list[dict[str, Any]] = []
    open_space_features: list[dict[str, Any]] = []
    poi_features: list[dict[str, Any]] = []

    provenance_base = {
        "source_provider": "osm_overpass",
        "licence": "ODbL-1.0 (© OpenStreetMap contributors)",
        "retrieved_at": retrieved_at,
        "original_crs": "EPSG:4326",
        "normalized_crs": normalized_crs,
    }

    for el in osm_elements:
        tags: dict[str, Any] = el.get("tags") or {}
        osm_ref = f"{el.get('type')}/{el.get('id')}"

        # 1. Buildings (including building:part, stadiums, sports centres, and landmark areas)
        if (
            "building" in tags
            or "building:part" in tags
            or tags.get("leisure") in ("stadium", "sports_centre")
        ):
            poly = _extract_polygon_from_element(el)
            if poly is None or poly.is_empty:
                stats.geometries_dropped += 1
                continue
            if not poly.is_valid:
                poly = make_valid(poly)
                stats.geometries_repaired += 1
                if poly.is_empty or poly.geom_type not in ("Polygon", "MultiPolygon"):
                    stats.geometries_dropped += 1
                    continue

            known_h = parse_height_meters(tags.get("height"))
            levels = parse_levels(tags.get("building:levels"))
            if known_h is not None:
                height_source = "source_verified"
                effective_h = known_h
                stats.buildings_with_known_heights += 1
            elif levels is not None:
                height_source = "estimated"
                effective_h = round(levels * 3.2, 2)
                stats.buildings_with_estimated_heights += 1
            else:
                height_source = "missing"
                effective_h = None
                stats.buildings_missing_heights += 1

            building_features.append(
                {
                    "type": "Feature",
                    "geometry": mapping(poly),
                    "properties": {
                        "feature_layer": "building",
                        "osm_id": osm_ref,
                        "name": tags.get("name"),
                        "category": tags.get("building") or tags.get("leisure") or tags.get("amenity"),
                        "amenity": tags.get("amenity"),
                        "religion": tags.get("religion"),
                        "healthcare": tags.get("healthcare"),
                        "historic": tags.get("historic"),
                        "tourism": tags.get("tourism"),
                        "height_m": effective_h,
                        "levels": levels,
                        "height_source": height_source,
                        "roof_shape": tags.get("roof:shape"),
                        "roof_material": tags.get("roof:material"),
                        "provenance": provenance_base,
                    },
                }
            )
            continue

        # 2. Roads & pedestrian paths
        if "highway" in tags and el.get("type") == "way" and isinstance(el.get("geometry"), list):
            coords = _coords_from_osm_geometry(el["geometry"])
            if len(coords) < 2:
                stats.geometries_dropped += 1
                continue
            line = LineString(coords)
            if not line.is_valid:
                line = make_valid(line)
                stats.geometries_repaired += 1
            if line.is_empty:
                stats.geometries_dropped += 1
                continue

            hw = str(tags.get("highway"))
            is_pedestrian = hw in PEDESTRIAN_HIGHWAYS
            if is_pedestrian:
                stats.pedestrian_paths_count += 1

            road_features.append(
                {
                    "type": "Feature",
                    "geometry": mapping(line),
                    "properties": {
                        "feature_layer": "pedestrian_path" if is_pedestrian else "road",
                        "osm_id": osm_ref,
                        "name": tags.get("name"),
                        "highway": hw,
                        "is_pedestrian": is_pedestrian,
                        "surface": tags.get("surface"),
                        "lanes": tags.get("lanes"),
                        "width": tags.get("width"),
                        "provenance": provenance_base,
                    },
                }
            )
            continue

        # 3. Water bodies & parks / open spaces
        is_water = tags.get("natural") == "water" or "waterway" in tags
        is_park = tags.get("leisure") == "park" or tags.get("landuse") in (
            "grass",
            "forest",
            "recreation_ground",
            "meadow",
            "park",
        )
        if is_water or is_park:
            poly = _extract_polygon_from_element(el)
            if poly is not None and not poly.is_empty:
                if not poly.is_valid:
                    poly = make_valid(poly)
                    stats.geometries_repaired += 1
                if poly.geom_type in ("Polygon", "MultiPolygon"):
                    if is_water:
                        stats.water_count += 1
                    else:
                        stats.parks_count += 1
                    open_space_features.append(
                        {
                            "type": "Feature",
                            "geometry": mapping(poly),
                            "properties": {
                                "feature_layer": "water" if is_water else "park_or_open_space",
                                "osm_id": osm_ref,
                                "name": tags.get("name"),
                                "category": tags.get("waterway") or tags.get("leisure") or tags.get("landuse") or "water",
                                "provenance": provenance_base,
                            },
                        }
                    )
            continue

        # 4. Point POIs & Trees
        if el.get("type") == "node" and "lon" in el and "lat" in el:
            lon_v = float(el["lon"])
            lat_v = float(el["lat"])
            if tags.get("natural") == "tree":
                stats.trees_count += 1
                poi_features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [lon_v, lat_v]},
                        "properties": {
                            "feature_layer": "tree",
                            "osm_id": osm_ref,
                            "name": tags.get("name"),
                            "category": "tree",
                            "provenance": provenance_base,
                        },
                    }
                )
            elif any(k in tags for k in ("amenity", "historic", "tourism")):
                poi_cat = tags.get("amenity") or tags.get("historic") or tags.get("tourism") or "poi"
                stats.pois_count += 1
                poi_features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [lon_v, lat_v]},
                        "properties": {
                            "feature_layer": "poi",
                            "osm_id": osm_ref,
                            "name": tags.get("name"),
                            "category": poi_cat,
                            "religion": tags.get("religion"),
                            "provenance": provenance_base,
                        },
                    }
                )

    building_features = _compute_metric_measures(building_features, normalized_crs, "area")
    road_features = _compute_metric_measures(road_features, normalized_crs, "length")
    open_space_features = _compute_metric_measures(open_space_features, normalized_crs, "area")

    stats.buildings_count = len(building_features)
    stats.roads_count = len(road_features)
    stats.total_road_length_m = round(
        sum(float(f["properties"].get("length_m", 0.0)) for f in road_features), 2
    )

    return UnifiedGeographicDataset(
        aoi_bbox=aoi_bbox,
        original_crs="EPSG:4326",
        normalized_crs=normalized_crs,
        buildings={"type": "FeatureCollection", "features": building_features},
        roads={"type": "FeatureCollection", "features": road_features},
        open_spaces={"type": "FeatureCollection", "features": open_space_features},
        pois={"type": "FeatureCollection", "features": poi_features},
        terrain=terrain,
        validation_stats=stats,
    )

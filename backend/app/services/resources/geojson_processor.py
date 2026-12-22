"""GeoJSON resource parsing, CRS normalization, geometry repair, and dynamic feature classification."""

import json
from typing import Any, Optional

from pydantic import BaseModel, Field
from pyproj import CRS, Transformer
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon, mapping, shape
from shapely.ops import transform
from shapely.validation import make_valid

from app.services.providers.overpass import parse_height_meters, parse_levels
from app.services.unified_geo import PEDESTRIAN_HIGHWAYS

_NON_BUILDING_LANDUSE = {
    "residential",
    "commercial",
    "industrial",
    "retail",
    "military",
    "construction",
    "farmland",
    "quarry",
    "cemetery",
    "allotments",
    "hospital",
    "education",
    "religious",
}


class GeoJSONProcessingResult(BaseModel):
    source_crs: str = "EPSG:4326"
    normalized_crs: str = "EPSG:4326"
    buildings: list[dict[str, Any]] = Field(default_factory=list)
    roads: list[dict[str, Any]] = Field(default_factory=list)
    open_spaces: list[dict[str, Any]] = Field(default_factory=list)
    pois: list[dict[str, Any]] = Field(default_factory=list)
    valid_count: int = 0
    repaired_count: int = 0
    duplicate_count: int = 0
    unsupported_or_invalid: list[str] = Field(default_factory=list)
    bbox: Optional[list[float]] = None


def _detect_geojson_crs(raw: dict[str, Any], features: list[dict[str, Any]]) -> str:
    """Detect CRS from GeoJSON 'crs' member or coordinate magnitude heuristics."""
    crs_obj = raw.get("crs")
    if isinstance(crs_obj, dict):
        name = str((crs_obj.get("properties") or {}).get("name") or "")
        if "EPSG" in name.upper():
            parts = name.replace("::", ":").split(":")
            for i, p in enumerate(parts):
                if p.upper() == "EPSG" and i + 1 < len(parts) and parts[i + 1].isdigit():
                    return f"EPSG:{parts[i + 1]}"

    for feat in features:
        coords = (feat.get("geometry") or {}).get("coordinates")
        if coords:
            pt = coords
            while isinstance(pt, list) and pt and isinstance(pt[0], list):
                pt = pt[0]
            if isinstance(pt, list) and len(pt) >= 2 and isinstance(pt[0], (int, float)):
                if abs(pt[0]) <= 180.0 and abs(pt[1]) <= 90.0:
                    return "EPSG:4326"
                raise ValueError(
                    f"Coordinates ({pt[0]}, {pt[1]}) are outside WGS84 lon/lat bounds and no EPSG CRS was declared."
                )
    return "EPSG:4326"


def _is_building_polygon(props: dict[str, Any], geom_deg: Polygon | MultiPolygon) -> bool:
    """Determine if a polygon represents an actual building rather than a landuse/campus/boundary zone."""
    b_tag = str(props.get("building") or "").lower()
    if b_tag and b_tag not in ("no", "false"):
        return True
    layer = str(props.get("feature_layer") or props.get("layer") or "").lower()
    if layer == "building":
        return True

    # Explicit non-building OSM / GIS tags must never be extruded as buildings
    if any(k in props for k in ("landuse", "leisure", "boundary", "place", "natural", "waterway", "highway", "man_made")):
        return False
    if props.get("amenity") in ("parking", "hospital", "school", "college", "university") and "building" not in props:
        return False

    # Custom GeoJSON without OSM tags: treat reasonably sized polygons as buildings (not huge city-wide zones)
    return geom_deg.area < 0.00001


def process_geojson_bytes(data: bytes, filename: str) -> GeoJSONProcessingResult:
    """Parse, validate, reproject, deduplicate, and classify an uploaded GeoJSON/JSON file."""
    if not data:
        raise ValueError(f"GeoJSON file '{filename}' is empty.")
    try:
        raw = json.loads(data.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Invalid JSON in '{filename}': {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError(f"GeoJSON '{filename}' must be a JSON object.")

    gtype = raw.get("type")
    if gtype == "Feature":
        raw_features = [raw]
    elif gtype == "FeatureCollection":
        raw_features = raw.get("features")
        if not isinstance(raw_features, list):
            raise ValueError(f"GeoJSON FeatureCollection '{filename}' is missing 'features' list.")
    else:
        raise ValueError(f"Unsupported GeoJSON type '{gtype}' in '{filename}'.")

    source_crs = _detect_geojson_crs(raw, raw_features)
    transformer: Optional[Transformer] = None
    if source_crs != "EPSG:4326":
        transformer = Transformer.from_crs(CRS.from_string(source_crs), CRS.from_epsg(4326), always_xy=True)

    result = GeoJSONProcessingResult(source_crs=source_crs, normalized_crs="EPSG:4326")
    seen_wkb: set[bytes] = set()
    min_lon, min_lat, max_lon, max_lat = 180.0, 90.0, -180.0, -90.0

    for idx, feat in enumerate(raw_features):
        if not isinstance(feat, dict) or feat.get("type") != "Feature":
            result.unsupported_or_invalid.append(f"Feature #{idx}: not a valid Feature object.")
            continue
        geom_raw = feat.get("geometry")
        if not isinstance(geom_raw, dict):
            result.unsupported_or_invalid.append(f"Feature #{idx}: missing geometry.")
            continue

        try:
            geom = shape(geom_raw)
        except Exception as exc:
            result.unsupported_or_invalid.append(f"Feature #{idx}: unparseable geometry ({exc}).")
            continue

        if geom.is_empty:
            result.unsupported_or_invalid.append(f"Feature #{idx}: empty geometry.")
            continue

        if not geom.is_valid:
            geom = make_valid(geom)
            result.repaired_count += 1
            if geom.is_empty:
                result.unsupported_or_invalid.append(f"Feature #{idx}: geometry could not be repaired.")
                continue

        if transformer is not None:
            geom = transform(transformer.transform, geom)

        if geom.geom_type not in ("Polygon", "MultiPolygon", "LineString", "MultiLineString", "Point"):
            result.unsupported_or_invalid.append(f"Feature #{idx}: unsupported geometry type '{geom.geom_type}'.")
            continue

        wkb_key = geom.normalize().wkb
        if wkb_key in seen_wkb:
            result.duplicate_count += 1
            continue
        seen_wkb.add(wkb_key)

        b = geom.bounds
        min_lon, min_lat = min(min_lon, b[0]), min(min_lat, b[1])
        max_lon, max_lat = max(max_lon, b[2]), max(max_lat, b[3])

        props = dict(feat.get("properties") or {})
        feat_id = str(props.get("@id") or props.get("id") or f"geojson_{filename}_{idx}")
        prov = {
            "source_provider": "user_geojson",
            "filename": filename,
            "licence": "User-Provided",
            "original_crs": source_crs,
            "normalized_crs": "EPSG:4326",
            "confidence_tier": "source_verified",
        }

        if isinstance(geom, Point):
            if props.get("natural") == "tree":
                result.pois.append(
                    {
                        "type": "Feature",
                        "geometry": mapping(geom),
                        "properties": {
                            "feature_layer": "tree",
                            "osm_id": feat_id,
                            "name": props.get("name"),
                            "category": "tree",
                            "provenance": prov,
                        },
                    }
                )
            else:
                poi_cat = props.get("amenity") or props.get("shop") or props.get("historic") or props.get("tourism") or "poi"
                result.pois.append(
                    {
                        "type": "Feature",
                        "geometry": mapping(geom),
                        "properties": {
                            "feature_layer": "poi",
                            "osm_id": feat_id,
                            "name": props.get("name"),
                            "category": poi_cat,
                            "religion": props.get("religion"),
                            "provenance": prov,
                        },
                    }
                )
            result.valid_count += 1
            continue

        if isinstance(geom, (Polygon, MultiPolygon)):
            layer = str(props.get("feature_layer") or props.get("layer") or "").lower()
            is_water = (
                layer == "water"
                or props.get("natural") == "water"
                or "waterway" in props
                or props.get("leisure") == "swimming_pool"
            )
            is_park = (
                layer in ("park", "park_or_open_space", "open_space")
                or props.get("leisure") in ("park", "recreation_ground", "playground", "garden", "pitch")
                or props.get("landuse") in ("park", "grass", "forest", "recreation_ground", "meadow")
            )

            if is_water or is_park:
                result.open_spaces.append(
                    {
                        "type": "Feature",
                        "geometry": mapping(geom),
                        "properties": {
                            **props,
                            "feature_layer": "water" if is_water else "park_or_open_space",
                            "osm_id": feat_id,
                            "name": props.get("name"),
                            "category": props.get("category") or ("water" if is_water else "park"),
                            "provenance": prov,
                        },
                    }
                )
            elif _is_building_polygon(props, geom):
                known_h = parse_height_meters(props.get("height") or props.get("height_m"))
                levels = parse_levels(props.get("building:levels") or props.get("levels"))
                if known_h is not None:
                    h_val, h_src = known_h, "source_verified"
                elif levels is not None:
                    h_val, h_src = round(levels * 3.2, 2), "estimated"
                else:
                    h_val, h_src = None, "missing"

                result.buildings.append(
                    {
                        "type": "Feature",
                        "geometry": mapping(geom),
                        "properties": {
                            **props,
                            "feature_layer": "building",
                            "osm_id": feat_id,
                            "name": props.get("name"),
                            "category": props.get("building") or props.get("category") or "yes",
                            "height_m": h_val,
                            "levels": levels,
                            "height_source": h_src,
                            "roof_shape": props.get("roof:shape") or props.get("roof_shape"),
                            "provenance": prov,
                        },
                    }
                )
            else:
                # Landuse / campus / boundary polygon: keep name as POI label if named, never extrude as building
                if props.get("name"):
                    c = geom.centroid
                    poi_cat = (
                        props.get("amenity")
                        or props.get("leisure")
                        or props.get("landuse")
                        or "campus"
                    )
                    result.pois.append(
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [c.x, c.y]},
                            "properties": {
                                "feature_layer": "poi",
                                "osm_id": feat_id,
                                "name": props.get("name"),
                                "category": poi_cat,
                                "provenance": prov,
                            },
                        }
                    )
        elif isinstance(geom, (LineString, MultiLineString)):
            hw = str(props.get("highway") or props.get("road_type") or "residential")
            is_ped = hw in PEDESTRIAN_HIGHWAYS or bool(props.get("is_pedestrian"))
            result.roads.append(
                {
                    "type": "Feature",
                    "geometry": mapping(geom),
                    "properties": {
                        **props,
                        "feature_layer": "pedestrian_path" if is_ped else "road",
                        "osm_id": feat_id,
                        "name": props.get("name"),
                        "highway": hw,
                        "is_pedestrian": is_ped,
                        "width": props.get("width"),
                        "provenance": prov,
                    },
                }
            )

        result.valid_count += 1

    if min_lon < max_lon and min_lat < max_lat:
        result.bbox = [round(min_lon, 6), round(min_lat, 6), round(max_lon, 6), round(max_lat, 6)]

    return result

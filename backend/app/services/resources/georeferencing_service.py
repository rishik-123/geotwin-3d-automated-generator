"""Georeferencing service for aligning PDF page coordinates to EPSG:4326."""

import math
from typing import Any, Optional

import numpy as np
from pyproj import CRS, Transformer
from shapely.geometry import LineString, Polygon, mapping, shape
from shapely.ops import transform

from app.schemas.resource import ControlPointPair, GeoreferenceInfo
from app.services.providers.aoi import select_utm_crs


def georeference_pdf_features(
    *,
    polygons: list[dict[str, Any]],
    lines: list[dict[str, Any]],
    page_width_pt: float,
    page_height_pt: float,
    control_points: list[ControlPointPair],
    target_bbox: Optional[list[float]] = None,
    filename: str = "site_plan.pdf",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], GeoreferenceInfo]:
    """
    Transform PDF page coordinates (points, top-left origin) into EPSG:4326.
    Supports:
      1. Least-squares affine transform from >= 3 control points (with RMSE in meters).
      2. Bounding-box extent mapping when target_bbox [minLon, minLat, maxLon, maxLat] is confirmed.
    """
    if len(control_points) >= 3:
        src = np.array([[cp.pdf_x, cp.pdf_y, 1.0] for cp in control_points], dtype=np.float64)
        dst_lon = np.array([cp.lon for cp in control_points], dtype=np.float64)
        dst_lat = np.array([cp.lat for cp in control_points], dtype=np.float64)

        coeff_lon, _, _, _ = np.linalg.lstsq(src, dst_lon, rcond=None)
        coeff_lat, _, _, _ = np.linalg.lstsq(src, dst_lat, rcond=None)

        pred_lon = src @ coeff_lon
        pred_lat = src @ coeff_lat

        # Compute RMSE in local UTM meters
        c_lon = float(np.mean(dst_lon))
        c_lat = float(np.mean(dst_lat))
        utm = select_utm_crs(c_lon, c_lat)
        tr = Transformer.from_crs(CRS.from_epsg(4326), CRS.from_string(utm), always_xy=True)
        errs_m = []
        for plon, plat, tlon, tlat in zip(pred_lon, pred_lat, dst_lon, dst_lat):
            px, py = tr.transform(plon, plat)
            tx, ty = tr.transform(tlon, tlat)
            errs_m.append(math.hypot(px - tx, py - ty))
        rmse_m = round(float(np.sqrt(np.mean(np.square(errs_m)))), 3)

        def _affine_fn(xs, ys, zs=None):
            if isinstance(xs, (list, tuple)):
                lons = [float(coeff_lon[0] * x + coeff_lon[1] * y + coeff_lon[2]) for x, y in zip(xs, ys)]
                lats = [float(coeff_lat[0] * x + coeff_lat[1] * y + coeff_lat[2]) for x, y in zip(xs, ys)]
                return (lons, lats) if zs is None else (lons, lats, zs)
            lon = float(coeff_lon[0] * xs + coeff_lon[1] * ys + coeff_lon[2])
            lat = float(coeff_lat[0] * xs + coeff_lat[1] * ys + coeff_lat[2])
            return (lon, lat) if zs is None else (lon, lat, zs)

        method = "affine_control_points"
        params = {
            "control_point_count": len(control_points),
            "coeff_lon": [round(float(v), 8) for v in coeff_lon],
            "coeff_lat": [round(float(v), 8) for v in coeff_lat],
        }
        transform_fn = _affine_fn

    elif target_bbox and len(target_bbox) == 4:
        min_lon, min_lat, max_lon, max_lat = target_bbox
        if not (min_lon < max_lon and min_lat < max_lat):
            raise ValueError("Invalid target_bbox for PDF georeferencing.")
        w = max(page_width_pt, 1.0)
        h = max(page_height_pt, 1.0)

        # PDF y=0 is top, y=h is bottom -> invert y for latitude
        def _bbox_fn(xs, ys, zs=None):
            if isinstance(xs, (list, tuple)):
                lons = [min_lon + (float(x) / w) * (max_lon - min_lon) for x in xs]
                lats = [max_lat - (float(y) / h) * (max_lat - min_lat) for y in ys]
                return (lons, lats) if zs is None else (lons, lats, zs)
            lon = min_lon + (float(xs) / w) * (max_lon - min_lon)
            lat = max_lat - (float(ys) / h) * (max_lat - min_lat)
            return (lon, lat) if zs is None else (lon, lat, zs)

        rmse_m = None
        method = "admin_bbox_extent"
        params = {"target_bbox": target_bbox, "page_width_pt": w, "page_height_pt": h}
        transform_fn = _bbox_fn
    else:
        return [], [], GeoreferenceInfo(
            status="unreferenced",
            detail="PDF lacks geographic coordinates; provide >= 3 control points or a target bounding box.",
        )

    prov = {
        "source_provider": "user_pdf",
        "filename": filename,
        "licence": "User-Provided",
        "georeference_method": method,
        "confidence_tier": "inferred_pdf",
    }

    geo_buildings: list[dict[str, Any]] = []
    geo_roads: list[dict[str, Any]] = []
    b_min_lon, b_min_lat, b_max_lon, b_max_lat = 180.0, 90.0, -180.0, -90.0

    for idx, pfeat in enumerate(polygons):
        g = transform(transform_fn, shape(pfeat["geometry"]))
        if not isinstance(g, Polygon) or g.is_empty:
            continue
        bd = g.bounds
        b_min_lon, b_min_lat = min(b_min_lon, bd[0]), min(b_min_lat, bd[1])
        b_max_lon, b_max_lat = max(b_max_lon, bd[2]), max(b_max_lat, bd[3])
        props = pfeat.get("properties") or {}
        geo_buildings.append(
            {
                "type": "Feature",
                "geometry": mapping(g),
                "properties": {
                    "feature_layer": "building",
                    "osm_id": props.get("shape_id") or f"pdf_poly_{idx}",
                    "name": props.get("name"),
                    "category": "yes",
                    "height_m": None,
                    "height_source": "missing",
                    "provenance": prov,
                },
            }
        )

    for idx, lfeat in enumerate(lines):
        g = transform(transform_fn, shape(lfeat["geometry"]))
        if not isinstance(g, LineString) or g.is_empty:
            continue
        bd = g.bounds
        b_min_lon, b_min_lat = min(b_min_lon, bd[0]), min(b_min_lat, bd[1])
        b_max_lon, b_max_lat = max(b_max_lon, bd[2]), max(b_max_lat, bd[3])
        props = lfeat.get("properties") or {}
        geo_roads.append(
            {
                "type": "Feature",
                "geometry": mapping(g),
                "properties": {
                    "feature_layer": "road",
                    "osm_id": props.get("shape_id") or f"pdf_line_{idx}",
                    "highway": "residential",
                    "is_pedestrian": False,
                    "provenance": prov,
                },
            }
        )

    out_bbox = (
        [round(b_min_lon, 6), round(b_min_lat, 6), round(b_max_lon, 6), round(b_max_lat, 6)]
        if b_min_lon < b_max_lon and b_min_lat < b_max_lat
        else target_bbox
    )

    info = GeoreferenceInfo(
        status="georeferenced",
        method=method,
        target_crs="EPSG:4326",
        bbox=out_bbox,
        rmse_meters=rmse_m,
        transform_params=params,
        detail=f"Georeferenced {len(geo_buildings)} polygons and {len(geo_roads)} lines via {method}.",
    )
    return geo_buildings, geo_roads, info

"""3D road and pedestrian path generator from LineString / MultiLineString centerlines."""

import re
from typing import Any, Optional

import numpy as np
from pydantic import BaseModel, Field
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon, shape
import trimesh

from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.material_service import MaterialService
from app.services.generation.terrain_generator import TerrainSurface

MAIN_HIGHWAYS = {"motorway", "trunk", "primary", "secondary", "tertiary", "motorway_link", "trunk_link", "primary_link"}
_WIDTH_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:m|meters|metres)?\s*$", re.IGNORECASE)


class RoadGenerationResult(BaseModel):
    roads_processed: int = 0
    roads_generated: int = 0
    paths_generated: int = 0
    skipped: int = 0
    source_verified_widths: int = 0
    estimated_widths: int = 0
    warnings: list[str] = Field(default_factory=list)


def _parse_width(raw_width: Any) -> Optional[float]:
    if raw_width is None:
        return None
    m = _WIDTH_RE.match(str(raw_width))
    if not m:
        return None
    val = float(m.group(1))
    return val if 0.5 <= val <= 80.0 else None


def _extrude_ribbon(
    poly: Polygon,
    terrain: TerrainSurface,
    thickness_m: float,
    vertical_offset_m: float,
) -> trimesh.Trimesh:
    extruded = trimesh.creation.extrude_polygon(poly, height=thickness_m)
    verts = extruded.vertices.copy()
    ground_y = terrain.sample_elevation_at(poly.centroid.x, -poly.centroid.y)
    new_verts = np.column_stack([verts[:, 0], ground_y + vertical_offset_m + verts[:, 2], -verts[:, 1]])
    return trimesh.Trimesh(vertices=new_verts, faces=extruded.faces.copy(), process=False)


def generate_roads_and_paths(
    features: list[dict[str, Any]],
    coord_service: CoordinateService,
    terrain: TerrainSurface,
    materials: MaterialService,
    *,
    main_width_m: float = 11.0,
    residential_width_m: float = 6.5,
    pedestrian_width_m: float = 2.4,
) -> tuple[list[tuple[str, trimesh.Trimesh]], RoadGenerationResult]:
    """Generate 3D road and pedestrian path surfaces aligned to the terrain."""
    result = RoadGenerationResult(roads_processed=len(features))
    meshes: list[tuple[str, trimesh.Trimesh]] = []

    for idx, feat in enumerate(features):
        props = feat.get("properties") or {}
        osm_id = str(props.get("osm_id") or f"road_{idx}").replace("/", "_")
        geom_raw = feat.get("geometry")
        if not geom_raw:
            result.skipped += 1
            continue

        try:
            geom_wgs = shape(geom_raw)
            local_geom = coord_service.to_local_2d(geom_wgs)
        except Exception as exc:
            result.skipped += 1
            result.warnings.append(f"Skipped road '{osm_id}': {exc}")
            continue

        lines: list[LineString] = []
        if isinstance(local_geom, LineString):
            lines = [local_geom]
        elif isinstance(local_geom, MultiLineString):
            lines = list(local_geom.geoms)
        else:
            result.skipped += 1
            continue

        hw = str(props.get("highway") or "residential")
        is_ped = bool(props.get("is_pedestrian"))
        parsed_w = _parse_width(props.get("width"))

        if parsed_w is not None:
            width_m = parsed_w
            result.source_verified_widths += 1
        else:
            result.estimated_widths += 1
            if is_ped:
                width_m = pedestrian_width_m
            elif hw in MAIN_HIGHWAYS:
                width_m = main_width_m
            else:
                width_m = residential_width_m

        if is_ped:
            mat_key = "pedestrian_path"
            v_offset = 0.08
            thickness = 0.08
        elif hw in MAIN_HIGHWAYS:
            mat_key = "road_main"
            v_offset = 0.05
            thickness = 0.12
        else:
            mat_key = "road_residential"
            v_offset = 0.04
            thickness = 0.10

        part_meshes: list[trimesh.Trimesh] = []
        for line in lines:
            if line.is_empty or line.length < 0.5:
                continue
            buffered = line.buffer(width_m / 2.0, cap_style=2, join_style=2)
            polys = [buffered] if isinstance(buffered, Polygon) else (list(buffered.geoms) if isinstance(buffered, MultiPolygon) else [])
            for poly in polys:
                if poly.is_empty or poly.area < 0.5:
                    continue
                try:
                    ribbon = _extrude_ribbon(poly, terrain, thickness, v_offset)
                    materials.apply_material(ribbon, mat_key)
                    part_meshes.append(ribbon)
                except Exception as exc:
                    result.warnings.append(f"Road '{osm_id}' surface extrusion failed: {exc}")

        if not part_meshes:
            result.skipped += 1
            continue

        combined = part_meshes[0] if len(part_meshes) == 1 else trimesh.util.concatenate(part_meshes)
        prefix = "path" if is_ped else "road"
        meshes.append((f"{prefix}_{osm_id}", combined))
        if is_ped:
            result.paths_generated += 1
        else:
            result.roads_generated += 1

    return meshes, result

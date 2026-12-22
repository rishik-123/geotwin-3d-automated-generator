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


def _extrude_ribbon_unused(
def _densify_line(line: LineString, max_seg_m: float = 8.0) -> list[tuple[float, float]]:
    """Subdivide long road segments so vertices follow undulating DEM terrain smoothly."""
    coords = list(line.coords)
    if len(coords) < 2:
        return [(float(c[0]), float(c[1])) for c in coords]
    out: list[tuple[float, float]] = [(float(coords[0][0]), float(coords[0][1]))]
    for i in range(len(coords) - 1):
        x0, y0 = float(coords[i][0]), float(coords[i][1])
        x1, y1 = float(coords[i + 1][0]), float(coords[i + 1][1])
        dist = float(np.hypot(x1 - x0, y1 - y0))
        steps = max(1, int(np.ceil(dist / max_seg_m)))
        for s in range(1, steps + 1):
            t = s / steps
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return out


def _drape_line_ribbon(
    line: LineString,
    width_m: float,
    terrain: TerrainSurface,
    thickness_m: float,
    vertical_offset_m: float,
) -> Optional[trimesh.Trimesh]:
    """Build a terrain-draped 3D road ribbon with per-vertex ground elevation sampling."""
    pts = _densify_line(line, max_seg_m=8.0)
    if len(pts) < 2:
        return None

    half_w = width_m / 2.0
    n = len(pts)
    top_verts = np.zeros((n * 2, 3), dtype=np.float64)

    for i, (px, py) in enumerate(pts):
        if i == 0:
            dx, dy = pts[1][0] - px, pts[1][1] - py
        elif i == n - 1:
            dx, dy = px - pts[n - 2][0], py - pts[n - 2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]

        seg_len = float(np.hypot(dx, dy))
        if seg_len < 1e-6:
            nx, ny = 1.0, 0.0
        else:
            nx, ny = -dy / seg_len, dx / seg_len

        lx, ly = px + nx * half_w, py + ny * half_w
        rx, ry = px - nx * half_w, py - ny * half_w
        gl_y = terrain.sample_elevation_at(lx, -ly) + vertical_offset_m + thickness_m
        gr_y = terrain.sample_elevation_at(rx, -ry) + vertical_offset_m + thickness_m

        top_verts[i * 2] = [lx, gl_y, -ly]
        top_verts[i * 2 + 1] = [rx, gr_y, -ry]

    faces: list[list[int]] = []
    for i in range(n - 1):
        a = i * 2
        b = i * 2 + 1
        c = (i + 1) * 2
        d = (i + 1) * 2 + 1
        faces.append([a, b, c])
        faces.append([b, d, c])

    if not faces:
        return None
    return trimesh.Trimesh(vertices=top_verts, faces=np.array(faces, dtype=np.int64), process=False)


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
            try:
                ribbon = _drape_line_ribbon(line, width_m, terrain, thickness, v_offset)
                if ribbon is not None:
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

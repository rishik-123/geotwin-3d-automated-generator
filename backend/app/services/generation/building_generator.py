"""3D architectural building mesh generator with procedural facade UVs, rooftops, and category styles."""

from typing import Any, Optional

import numpy as np
from pydantic import BaseModel, Field
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.validation import make_valid
import trimesh

from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.material_service import MaterialService
from app.services.generation.terrain_generator import TerrainSurface


class GeneratedBuildingNode(BaseModel):
    node_name: str
    osm_id: Optional[str] = None
    name: Optional[str] = None
    category: Optional[str] = None
    semantic_type: str = "residential"
    height_m: float
    height_source: str
    roof_shape: Optional[str] = None
    label_pos: Optional[list[float]] = None


class BuildingGenerationResult(BaseModel):
    buildings_processed: int = 0
    buildings_generated: int = 0
    buildings_skipped: int = 0
    source_verified_heights: int = 0
    estimated_level_heights: int = 0
    estimated_fallback_heights: int = 0
    warnings: list[str] = Field(default_factory=list)
    nodes: list[GeneratedBuildingNode] = Field(default_factory=list)


def _classify_building(props: dict[str, Any], idx: int) -> tuple[str, str, str]:
    """Classify building into (semantic_type, facade_material_key, roof_material_key)."""
    amenity = str(props.get("amenity") or "").lower()
    cat = str(props.get("category") or "").lower()
    healthcare = str(props.get("healthcare") or "").lower()
    historic = str(props.get("historic") or "").lower()
    name = str(props.get("name") or "").lower()

    if amenity in ("hospital", "clinic") or healthcare or cat == "hospital" or "hospital" in name:
        return "hospital", "facade_hospital", "building_roof_slate"
    if amenity == "place_of_worship" or cat in ("mosque", "temple", "church", "cathedral", "chapel") or any(
        w in name for w in ("masjid", "mosque", "temple", "mandir", "church", "cathedral", "gurudwara")
    ):
        return "religious", "facade_religious", "building_roof_warm"
    if historic or cat in ("civic", "public", "government"):
        return "heritage", "facade_heritage", "building_roof_terracotta"
    if cat in ("commercial", "office", "retail", "hotel", "bank") or amenity in ("bank", "school", "college", "university"):
        return "commercial", "facade_commercial", "building_roof_slate"

    res_variants = ("facade_residential_1", "facade_residential_2", "facade_residential_3", "facade_residential_4")
    roof_variants = ("building_roof_terracotta", "building_roof_slate", "building_roof_warm")
    return "residential", res_variants[idx % len(res_variants)], roof_variants[idx % len(roof_variants)]


def _build_textured_walls(poly: Polygon, ground_y: float, height_m: float) -> trimesh.Trimesh:
    """Build UV-mapped vertical wall quads for a building polygon (outer ring) so facade textures tile cleanly."""
    coords = list(poly.exterior.coords)
    if len(coords) < 4:
        raise ValueError("Polygon has fewer than 3 distinct vertices.")

    # Ensure CCW orientation in 2D plan so outward normals point outward
    if not poly.exterior.is_ccw:
        coords = list(reversed(coords))

    verts: list[list[float]] = []
    uvs: list[list[float]] = []
    faces: list[list[int]] = []

    tile_w_m = 12.0  # 4 window bays = 12m
    tile_h_m = 12.8  # 4 storeys * 3.2m = 12.8m
    v_top = max(height_m / tile_h_m, 0.25)

    for i in range(len(coords) - 1):
        x0, y0 = coords[i][0], coords[i][1]
        x1, y1 = coords[i + 1][0], coords[i + 1][1]
        seg_len = float(np.hypot(x1 - x0, y1 - y0))
        if seg_len < 0.05:
            continue

        u1 = max(seg_len / tile_w_m, 0.25)
        base_idx = len(verts)

        # In Y-up: (x, y_up, -y_plan)
        verts.extend(
            [
                [x0, ground_y, -y0],
                [x1, ground_y, -y1],
                [x1, ground_y + height_m, -y1],
                [x0, ground_y + height_m, -y0],
            ]
        )
        # PIL/glTF UV: v=0 at bottom, v=v_top at top
        uvs.extend([[0.0, 0.0], [u1, 0.0], [u1, v_top], [0.0, v_top]])
        faces.append([base_idx, base_idx + 1, base_idx + 2])
        faces.append([base_idx, base_idx + 2, base_idx + 3])

    return trimesh.Trimesh(
        vertices=np.array(verts, dtype=np.float64),
        faces=np.array(faces, dtype=np.int64),
        process=False,
    ), np.array(uvs, dtype=np.float64)


def _build_flat_roof(poly: Polygon, top_y: float) -> trimesh.Trimesh:
    """Triangulate a flat roof cap at top_y."""
    extruded = trimesh.creation.extrude_polygon(poly, height=0.25)
    verts = extruded.vertices.copy()
    new_verts = np.column_stack([verts[:, 0], top_y - 0.1 + verts[:, 2], -verts[:, 1]])
    return trimesh.Trimesh(vertices=new_verts, faces=extruded.faces.copy(), process=False)


def _build_rooftop_details(
    poly: Polygon,
    top_y: float,
    semantic_type: str,
    materials: MaterialService,
) -> list[tuple[str, trimesh.Trimesh]]:
    """Add schematic rooftop stairwell/HVAC/tank or dome for religious buildings."""
    details: list[tuple[str, trimesh.Trimesh]] = []
    cx, cy = poly.centroid.x, poly.centroid.y
    area = poly.area

    if semantic_type == "religious" and area >= 40.0:
        dome_r = min(max(np.sqrt(area) * 0.18, 1.5), 4.5)
        dome = trimesh.creation.icosphere(subdivisions=2, radius=dome_r)
        dome.apply_translation([cx, top_y + dome_r * 0.5, -cy])
        materials.apply_material(dome, "religious_dome")
        details.append(("dome", dome))
        return details

    if area >= 60.0:
        box_w = min(max(np.sqrt(area) * 0.14, 1.4), 3.6)
        bulkhead = trimesh.creation.box(extents=[box_w, 1.4, box_w])
        bulkhead.apply_translation([cx, top_y + 0.7, -cy])
        materials.apply_material(bulkhead, "rooftop_detail")
        details.append(("hvac", bulkhead))

    return details


def generate_buildings(
    features: list[dict[str, Any]],
    coord_service: CoordinateService,
    terrain: TerrainSurface,
    materials: MaterialService,
    *,
    default_height_m: float = 12.0,
) -> tuple[list[tuple[str, trimesh.Trimesh]], BuildingGenerationResult]:
    """Generate textured 3D buildings with rooftops and explicit height provenance."""
    result = BuildingGenerationResult(buildings_processed=len(features))
    meshes: list[tuple[str, trimesh.Trimesh]] = []
    seen_ids: set[str] = set()

    for idx, feat in enumerate(features):
        props = feat.get("properties") or {}
        osm_id = props.get("osm_id") or f"building_{idx}"
        if osm_id in seen_ids:
            result.buildings_skipped += 1
            result.warnings.append(f"Skipped duplicate building '{osm_id}'.")
            continue
        seen_ids.add(str(osm_id))

        geom_raw = feat.get("geometry")
        if not geom_raw:
            result.buildings_skipped += 1
            result.warnings.append(f"Skipped building '{osm_id}': missing geometry.")
            continue

        try:
            geom_wgs = shape(geom_raw)
            if not geom_wgs.is_valid:
                geom_wgs = make_valid(geom_wgs)
            local_geom = coord_service.to_local_2d(geom_wgs)
        except Exception as exc:
            result.buildings_skipped += 1
            result.warnings.append(f"Skipped building '{osm_id}': invalid geometry ({exc}).")
            continue

        polygons: list[Polygon] = []
        if isinstance(local_geom, Polygon):
            polygons = [local_geom]
        elif isinstance(local_geom, MultiPolygon):
            polygons = list(local_geom.geoms)
        else:
            result.buildings_skipped += 1
            result.warnings.append(f"Skipped building '{osm_id}': unsupported geometry type {local_geom.geom_type}.")
            continue

        semantic_type, facade_key, roof_key = _classify_building(props, idx)

        raw_height = props.get("height_m")
        raw_source = props.get("height_source", "missing")
        if raw_height is not None and float(raw_height) > 0:
            height_m = float(raw_height)
            if raw_source == "source_verified":
                height_source = "source_verified"
                result.source_verified_heights += 1
            else:
                height_source = "estimated_levels"
                result.estimated_level_heights += 1
        else:
            # Deterministic footprint-area-aware fallback height (clearly tagged estimated_fallback)
            total_area = sum(p.area for p in polygons if not p.is_empty)
            h_hash = sum(ord(ch) for ch in str(osm_id)) % 5
            if total_area < 75.0:
                height_m = 5.5 + h_hash * 0.6
            elif total_area < 350.0:
                height_m = float(default_height_m) - 2.0 + h_hash * 1.4
            else:
                height_m = float(default_height_m) + 3.0 + h_hash * 2.2
            height_source = "estimated_fallback"
            result.estimated_fallback_heights += 1

        safe_id = str(osm_id).replace("/", "_")
        base_node_name = f"building_{safe_id}"
        generated_any = False
        label_xyz: Optional[list[float]] = None

        for p_idx, poly in enumerate(polygons):
            if poly.is_empty or poly.area < 2.0:
                continue
            try:
                # Sample terrain at all exterior corners + centroid so buildings never float on slopes
                sample_pts = list(poly.exterior.coords) + [(poly.centroid.x, poly.centroid.y)]
                corner_elevs = [terrain.sample_elevation_at(float(px), -float(py)) for px, py in sample_pts]
                min_gy = min(corner_elevs)
                max_gy = max(corner_elevs)
                base_y = min_gy - 1.5
                top_y = max_gy + height_m
                effective_h = top_y - base_y

                walls_mesh, wall_uvs = _build_textured_walls(poly, base_y, effective_h)
                materials.apply_material(walls_mesh, facade_key, uv=wall_uvs)

                roof_mesh = _build_flat_roof(poly, top_y)
                materials.apply_material(roof_mesh, roof_key)

                suffix = "" if p_idx == 0 else f"_p{p_idx}"
                meshes.append((f"{base_node_name}{suffix}_walls", walls_mesh))
                meshes.append((f"{base_node_name}{suffix}_roof", roof_mesh))

                for d_name, d_mesh in _build_rooftop_details(poly, top_y, semantic_type, materials):
                    meshes.append((f"{base_node_name}{suffix}_{d_name}", d_mesh))

                if label_xyz is None:
                    label_xyz = [
                        round(float(poly.centroid.x), 2),
                        round(float(top_y + 3.0), 2),
                        round(float(-poly.centroid.y), 2),
                    ]
                generated_any = True
            except Exception as exc:
                result.warnings.append(f"Building '{osm_id}' part extrusion failed: {exc}")

        if not generated_any:
            result.buildings_skipped += 1
            continue

        result.buildings_generated += 1
        result.nodes.append(
            GeneratedBuildingNode(
                node_name=base_node_name,
                osm_id=str(osm_id),
                name=props.get("name"),
                category=props.get("amenity") or props.get("category"),
                semantic_type=semantic_type,
                height_m=round(height_m, 2),
                height_source=height_source,
                roof_shape=props.get("roof_shape"),
                label_pos=label_xyz,
            )
        )

    return meshes, result

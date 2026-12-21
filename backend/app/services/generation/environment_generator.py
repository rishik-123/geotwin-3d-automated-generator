"""Water bodies, parks/open spaces, and schematic 3D tree generator."""

from typing import Any, Optional

import numpy as np
from pydantic import BaseModel, Field
from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.validation import make_valid
import trimesh

from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.material_service import MaterialService
from app.services.generation.terrain_generator import TerrainSurface


class EnvironmentGenerationResult(BaseModel):
    features_processed: int = 0
    water_generated: int = 0
    parks_generated: int = 0
    trees_generated: int = 0
    skipped: int = 0
    warnings: list[str] = Field(default_factory=list)
    park_labels: list[dict[str, Any]] = Field(default_factory=list)


def _create_tree_meshes(
    x: float,
    ground_y: float,
    z: float,
    materials: MaterialService,
    scale: float = 1.0,
) -> tuple[trimesh.Trimesh, trimesh.Trimesh]:
    """Create a lightweight low-poly 3D tree (trunk + layered canopy)."""
    trunk_h = 2.6 * scale
    trunk = trimesh.creation.cylinder(radius=0.28 * scale, height=trunk_h, sections=6)
    trunk.apply_translation([x, ground_y + trunk_h / 2.0, z])
    materials.apply_material(trunk, "tree_trunk")

    canopy = trimesh.creation.icosphere(subdivisions=1, radius=2.1 * scale)
    canopy.apply_translation([x, ground_y + trunk_h + 1.3 * scale, z])
    materials.apply_material(canopy, "tree_canopy")
    return trunk, canopy


def generate_environment_features(
    features: list[dict[str, Any]],
    poi_features: list[dict[str, Any]],
    coord_service: CoordinateService,
    terrain: TerrainSurface,
    materials: MaterialService,
) -> tuple[list[tuple[str, trimesh.Trimesh]], EnvironmentGenerationResult]:
    """Generate 3D surfaces for water bodies, parks/open spaces, and schematic 3D trees."""
    result = EnvironmentGenerationResult(features_processed=len(features))
    meshes: list[tuple[str, trimesh.Trimesh]] = []
    seen_ids: set[str] = set()
    park_polygons: list[Polygon] = []

    for idx, feat in enumerate(features):
        props = feat.get("properties") or {}
        osm_id = str(props.get("osm_id") or f"env_{idx}").replace("/", "_")
        if osm_id in seen_ids:
            result.skipped += 1
            continue
        seen_ids.add(osm_id)

        geom_raw = feat.get("geometry")
        if not geom_raw:
            result.skipped += 1
            continue

        try:
            geom_wgs = shape(geom_raw)
            if not geom_wgs.is_valid:
                geom_wgs = make_valid(geom_wgs)
            local_geom = coord_service.to_local_2d(geom_wgs)
        except Exception as exc:
            result.skipped += 1
            result.warnings.append(f"Skipped open-space '{osm_id}': {exc}")
            continue

        polys: list[Polygon] = []
        if isinstance(local_geom, Polygon):
            polys = [local_geom]
        elif isinstance(local_geom, MultiPolygon):
            polys = list(local_geom.geoms)
        else:
            result.skipped += 1
            continue

        is_water = props.get("feature_layer") == "water"
        mat_key = "water" if is_water else "park_open_space"
        v_offset = 0.02 if is_water else 0.03
        thickness = 0.04

        part_meshes: list[trimesh.Trimesh] = []
        label_pos: Optional[list[float]] = None
        for poly in polys:
            if poly.is_empty or poly.area < 1.0:
                continue
            try:
                extruded = trimesh.creation.extrude_polygon(poly, height=thickness)
                verts = extruded.vertices.copy()
                ground_y = terrain.sample_elevation_at(poly.centroid.x, -poly.centroid.y)
                new_verts = np.column_stack([verts[:, 0], ground_y + v_offset + verts[:, 2], -verts[:, 1]])
                surf = trimesh.Trimesh(vertices=new_verts, faces=extruded.faces.copy(), process=False)
                materials.apply_material(surf, mat_key)
                part_meshes.append(surf)
                if not is_water:
                    park_polygons.append(poly)
                if label_pos is None:
                    label_pos = [round(float(poly.centroid.x), 2), round(float(ground_y + 4.5), 2), round(float(-poly.centroid.y), 2)]
            except Exception as exc:
                result.warnings.append(f"Open-space '{osm_id}' extrusion failed: {exc}")

        if not part_meshes:
            result.skipped += 1
            continue

        combined = part_meshes[0] if len(part_meshes) == 1 else trimesh.util.concatenate(part_meshes)
        prefix = "water" if is_water else "park"
        meshes.append((f"{prefix}_{osm_id}", combined))
        if is_water:
            result.water_generated += 1
        else:
            result.parks_generated += 1
            if props.get("name") and label_pos:
                result.park_labels.append({"text": props["name"], "category": "park", "position": label_pos})

    # Add 3D trees from explicit OSM natural=tree nodes + deterministic park scattering (capped for performance)
    trunks: list[trimesh.Trimesh] = []
    canopies: list[trimesh.Trimesh] = []

    for feat in poi_features:
        props = feat.get("properties") or {}
        if props.get("feature_layer") != "tree":
            continue
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        try:
            pt_local = coord_service.to_local_2d(shape(geom_raw))
            if isinstance(pt_local, Point):
                gy = terrain.sample_elevation_at(pt_local.x, -pt_local.y)
                t_mesh, c_mesh = _create_tree_meshes(pt_local.x, gy, -pt_local.y, materials, scale=1.0)
                trunks.append(t_mesh)
                canopies.append(c_mesh)
                result.trees_generated += 1
        except Exception:
            continue

    # If few/no explicit tree nodes in parks, scatter schematic trees inside parks
    if result.trees_generated < 40:
        for poly in park_polygons:
            if poly.area < 150.0:
                continue
            minx, miny, maxx, maxy = poly.bounds
            step = max(22.0, float(np.sqrt(poly.area) / 4.0))
            xs = np.arange(minx + 8.0, maxx - 8.0, step)
            ys = np.arange(miny + 8.0, maxy - 8.0, step)
            for px in xs:
                for py in ys:
                    if result.trees_generated >= 60:
                        break
                    if poly.contains(Point(float(px), float(py))):
                        gy = terrain.sample_elevation_at(float(px), -float(py))
                        t_mesh, c_mesh = _create_tree_meshes(float(px), gy, -float(py), materials, scale=1.05)
                        trunks.append(t_mesh)
                        canopies.append(c_mesh)
                        result.trees_generated += 1

    if trunks and canopies:
        meshes.append(("park_trees_trunks", trimesh.util.concatenate(trunks)))
        meshes.append(("park_trees_canopies", trimesh.util.concatenate(canopies)))

    return meshes, result

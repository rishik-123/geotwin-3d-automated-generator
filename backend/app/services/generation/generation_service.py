"""Orchestrates the 10-stage Phase 3 Automated 3D Generation Pipeline."""

import time
from typing import Callable, Optional

from shapely.geometry import Point, shape

from app.core.config import Settings
from app.services.generation.building_generator import generate_buildings
from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.environment_generator import generate_environment_features
from app.services.generation.gltf_exporter import (
    GenerationManifest,
    SceneLabel,
    build_generation_manifest,
    export_and_validate_glb,
)
from app.services.generation.material_service import MaterialService
from app.services.generation.mesh_assembler import assemble_scene
from app.services.generation.road_generator import generate_roads_and_paths
from app.services.generation.terrain_generator import generate_terrain_surface
from app.services.providers.imagery import fetch_satellite_imagery
from app.services.storage_service import StorageService
from app.services.unified_geo import UnifiedGeographicDataset

ProgressCallback = Callable[[str, int, str, str], None]


def run_3d_generation_pipeline(
    *,
    dataset: UnifiedGeographicDataset,
    project_id: str,
    dataset_job_id: str,
    generation_job_id: str,
    settings: Settings,
    storage: Optional[StorageService] = None,
    on_progress: Optional[ProgressCallback] = None,
) -> GenerationManifest:
    """Execute all 10 stages of the 3D generation engine synchronously."""
    t0 = time.monotonic()
    store = storage or StorageService(settings)

    def _report(stage_key: str, pct: int, label: str, msg: str) -> None:
        if on_progress:
            on_progress(stage_key, pct, label, msg)

    # 1. Dataset loading
    _report(
        "dataset_loading",
        10,
        "Stage 1: Dataset Loading",
        f"Loaded dataset ({dataset.validation_stats.buildings_count} buildings, "
        f"{dataset.validation_stats.roads_count} roads/paths).",
    )

    # 2. Coordinate normalization
    coord_service = CoordinateService(dataset.aoi_bbox, projected_crs=dataset.normalized_crs)
    _report(
        "coordinate_normalization",
        20,
        "Stage 2: Coordinate Normalization",
        f"Normalized to {coord_service.frame.projected_crs} "
        f"(extent {coord_service.frame.width_m:.1f}m × {coord_service.frame.depth_m:.1f}m).",
    )

    materials = MaterialService()

    # 2b. Optional satellite orthophoto imagery for terrain & flat-roof draping
    sat_res = fetch_satellite_imagery(dataset.aoi_bbox, settings)
    sat_image = sat_res.image if sat_res.status == "available" else None

    # 3. Terrain mesh generation
    terrain_surface = generate_terrain_surface(
        coord_service,
        materials,
        dataset.terrain,
        grid_resolution=settings.terrain_grid_resolution,
        satellite_image=sat_image,
    )
    _report(
        "terrain_generation",
        35,
        "Stage 3: Terrain Mesh Generation",
        f"Terrain generated ({'DEM-derived' if terrain_surface.metadata.terrain_derived else 'Flat-ground fallback'}, "
        f"{'satellite-draped' if sat_image is not None else 'procedural ground'}, "
        f"{terrain_surface.metadata.vertex_count} vertices).",
    )

    # 4. Building mesh generation
    building_meshes, building_res = generate_buildings(
        dataset.buildings.get("features", []),
        coord_service,
        terrain_surface,
        materials,
        default_height_m=settings.default_building_height_m,
        use_satellite_roofs=(sat_image is not None),
    )
    _report(
        "building_generation",
        50,
        "Stage 4: Building Mesh Generation",
        f"Generated {building_res.buildings_generated} 3D buildings "
        f"({building_res.source_verified_heights} verified, "
        f"{building_res.estimated_level_heights} level-est, "
        f"{building_res.estimated_fallback_heights} fallback, "
        f"{building_res.buildings_skipped} skipped).",
    )

    # 5. Road and path generation
    road_meshes, road_res = generate_roads_and_paths(
        dataset.roads.get("features", []),
        coord_service,
        terrain_surface,
        materials,
        main_width_m=settings.default_main_road_width_m,
        residential_width_m=settings.default_residential_road_width_m,
        pedestrian_width_m=settings.default_pedestrian_path_width_m,
    )
    _report(
        "road_generation",
        65,
        "Stage 5: Road & Path Generation",
        f"Generated {road_res.roads_generated} roads and {road_res.paths_generated} pedestrian paths.",
    )

    # 6. Water, parks, and 3D trees generation
    poi_features = dataset.pois.get("features", [])
    env_meshes, env_res = generate_environment_features(
        dataset.open_spaces.get("features", []),
        poi_features,
        coord_service,
        terrain_surface,
        materials,
    )
    _report(
        "environment_generation",
        75,
        "Stage 6: Water, Parks & Trees Generation",
        f"Generated {env_res.water_generated} water, {env_res.parks_generated} parks, {env_res.trees_generated} trees.",
    )

    # Collect POI labels (hospitals, religious places, schools, landmarks)
    poi_labels: list[SceneLabel] = []
    for pf in poi_features:
        props = pf.get("properties") or {}
        if props.get("feature_layer") != "poi" or not props.get("name"):
            continue
        try:
            pt_local = coord_service.to_local_2d(shape(pf["geometry"]))
            if isinstance(pt_local, Point):
                gy = terrain_surface.sample_elevation_at(pt_local.x, -pt_local.y)
                cat = str(props.get("category") or "poi")
                if cat in ("hospital", "clinic"):
                    cat = "hospital"
                elif cat == "place_of_worship":
                    cat = "religious"
                poi_labels.append(
                    SceneLabel(
                        text=str(props["name"]),
                        category=cat,
                        position=[round(pt_local.x, 2), round(gy + 8.0, 2), round(-pt_local.y, 2)],
                    )
                )
        except Exception:
            continue

    # 7. Scene assembly
    scene, assembly_stats = assemble_scene(
        terrain_mesh=terrain_surface.mesh,
        building_meshes=building_meshes,
        road_meshes=road_meshes,
        environment_meshes=env_meshes,
        scene_metadata={
            "project_id": project_id,
            "crs": coord_service.frame.projected_crs,
            "origin": [coord_service.frame.origin_lon, coord_service.frame.origin_lat],
        },
    )
    _report(
        "scene_assembly",
        85,
        "Stage 7: Scene Assembly",
        f"Assembled {assembly_stats.mesh_count} meshes ({assembly_stats.total_vertices} vertices).",
    )

    # 8 & 9. GLB/GLTF export + Model validation + RustFS upload (with temp file cleanup)
    glb_bytes, storage_meta, model_url = export_and_validate_glb(
        scene=scene,
        storage=store,
        generation_job_id=generation_job_id,
        project_id=project_id,
    )
    _report(
        "glb_export_validation",
        95,
        "Stage 8-9: GLB Export & Validation",
        f"Exported and verified GLB ({len(glb_bytes)} bytes, backend={storage_meta.storage_backend}, key={storage_meta.object_key}).",
    )

    duration = time.monotonic() - t0
    manifest = build_generation_manifest(
        project_id=project_id,
        dataset_job_id=dataset_job_id,
        generation_job_id=generation_job_id,
        frame=coord_service.frame,
        buildings=building_res,
        roads=road_res,
        environment=env_res,
        terrain=terrain_surface.metadata,
        assembly=assembly_stats,
        export_size_bytes=len(glb_bytes),
        duration_seconds=duration,
        storage_meta=storage_meta,
        model_url=model_url,
        extra_labels=poi_labels,
    )
    _report(
        "generation_summary",
        100,
        "Stage 10: 3D Generation Complete",
        f"3D twin ready in {duration:.2f}s ({manifest.building_count} buildings, {manifest.road_count} roads).",
    )
    return manifest

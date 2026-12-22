"""GLB export, post-export validation, and generation manifest creation."""

import io
from typing import Any, Optional

from pydantic import BaseModel, Field
import trimesh

from app.services.generation.building_generator import BuildingGenerationResult
from app.services.generation.coordinate_service import LocalCoordinateFrame
from app.services.generation.environment_generator import EnvironmentGenerationResult
from app.services.generation.mesh_assembler import SceneAssemblyStats
from app.services.generation.road_generator import RoadGenerationResult
from app.services.generation.terrain_generator import TerrainGenerationResult
from app.services.storage_service import StorageService, StoredObjectMetadata, sanitize_filename


class GLBExportError(RuntimeError):
    """Raised when GLB export or post-export validation fails."""


class SceneLabel(BaseModel):
    text: str
    category: str
    position: list[float]  # [x, y, z] in local 3D metric coordinates


class GenerationManifest(BaseModel):
    project_id: str
    dataset_job_id: str
    generation_job_id: str
    coordinate_reference_system: str
    local_origin: dict[str, float]
    building_count: int
    road_count: int
    path_count: int
    water_count: int
    park_count: int
    tree_count: int = 0
    terrain_info: TerrainGenerationResult
    generated_mesh_count: int
    total_vertices: int
    total_faces: int
    export_file_size_bytes: int
    generation_duration_seconds: float
    storage_backend: str
    storage_bucket: Optional[str] = None
    object_key: Optional[str] = None
    sha256: Optional[str] = None
    model_url: str
    labels: list[SceneLabel] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    skipped_features: int = 0
    provenance_summary: dict[str, Any] = Field(default_factory=dict)


def export_and_validate_glb(
    *,
    scene: trimesh.Scene,
    storage: StorageService,
    generation_job_id: str,
    project_id: Optional[str] = None,
) -> tuple[bytes, StoredObjectMetadata, str]:
    """
    Export trimesh.Scene to a temporary GLB file, validate by reloading,
    stream-upload to RustFS, verify remote size, and auto-clean temporary file.
    """
    with storage.temp_workspace(prefix="glb_") as tmp_dir:
        tmp_glb = tmp_dir / "scene.glb"
        glb_data = scene.export(file_type="glb")
        if not isinstance(glb_data, (bytes, bytearray)) or len(glb_data) < 20:
            raise GLBExportError("Exported GLB binary is empty or invalid.")

        glb_bytes = bytes(glb_data)
        if glb_bytes[:4] != b"glTF":
            raise GLBExportError("Exported file does not have a valid glTF binary header.")

        tmp_glb.write_bytes(glb_bytes)

        try:
            reloaded = trimesh.load(str(tmp_glb), file_type="glb")
            if isinstance(reloaded, trimesh.Scene) and len(reloaded.geometry) == 0:
                raise GLBExportError("Reloaded GLB scene contains zero geometries.")
        except Exception as exc:
            raise GLBExportError(f"Post-export GLB validation failed: {exc}") from exc

        safe_job = sanitize_filename(generation_job_id)
        meta = storage.upload_file(
            object_key=f"models/{safe_job}/scene.glb",
            file_path=tmp_glb,
            content_type="model/gltf-binary",
            original_filename=f"{safe_job}.glb",
            resource_type="glb_model",
            project_id=project_id,
            job_id=generation_job_id,
        )

    model_url = f"/api/v1/jobs/{generation_job_id}/model"
    return glb_bytes, meta, model_url


def build_generation_manifest(
    *,
    project_id: str,
    dataset_job_id: str,
    generation_job_id: str,
    frame: LocalCoordinateFrame,
    buildings: BuildingGenerationResult,
    roads: RoadGenerationResult,
    environment: EnvironmentGenerationResult,
    terrain: TerrainGenerationResult,
    assembly: SceneAssemblyStats,
    export_size_bytes: int,
    duration_seconds: float,
    storage_meta: StoredObjectMetadata,
    model_url: str,
    extra_labels: list[SceneLabel] | None = None,
) -> GenerationManifest:
    warnings = list(buildings.warnings) + list(roads.warnings) + list(environment.warnings)
    skipped = buildings.buildings_skipped + roads.skipped + environment.skipped

    labels: list[SceneLabel] = []
    seen_labels: set[str] = set()
    unnamed_idx = 1
    for node in buildings.nodes:
        if not node.label_pos:
            continue
        if node.name:
            text = node.name
        else:
            cat_label = (node.category or node.semantic_type or "Building").replace("_", " ").title()
            if cat_label.lower() == "yes":
                cat_label = node.semantic_type.replace("_", " ").title()
            text = f"{cat_label} #{unnamed_idx}"
            unnamed_idx += 1
        if text not in seen_labels:
            seen_labels.add(text)
            labels.append(SceneLabel(text=text, category=node.semantic_type, position=node.label_pos))

    for pl in environment.park_labels:
        if pl["text"] not in seen_labels:
            seen_labels.add(pl["text"])
            labels.append(SceneLabel(text=pl["text"], category=pl["category"], position=pl["position"]))

    if extra_labels:
        for lbl in extra_labels:
            if lbl.text not in seen_labels:
                seen_labels.add(lbl.text)
                labels.append(lbl)

    # Prioritize major landmarks/institutions/stadiums/parks first, then other named buildings
    priority_cats = {"religious", "hospital", "park", "heritage", "commercial"}
    labels.sort(
        key=lambda l: (
            0
            if (l.category in priority_cats or any(k in l.text.lower() for k in ("stadium", "hospital", "station", "masjid", "temple", "church", "college", "school", "garden")))
            else 1
        )
    )

    return GenerationManifest(
        project_id=project_id,
        dataset_job_id=dataset_job_id,
        generation_job_id=generation_job_id,
        coordinate_reference_system=frame.projected_crs,
        local_origin={
            "lon": frame.origin_lon,
            "lat": frame.origin_lat,
            "easting_m": frame.origin_easting_m,
            "northing_m": frame.origin_northing_m,
        },
        building_count=buildings.buildings_generated,
        road_count=roads.roads_generated,
        path_count=roads.paths_generated,
        water_count=environment.water_generated,
        park_count=environment.parks_generated,
        tree_count=environment.trees_generated,
        terrain_info=terrain,
        generated_mesh_count=assembly.mesh_count,
        total_vertices=assembly.total_vertices,
        total_faces=assembly.total_faces,
        export_file_size_bytes=export_size_bytes,
        generation_duration_seconds=round(duration_seconds, 3),
        storage_backend=storage_meta.storage_backend,
        storage_bucket=storage_meta.bucket,
        object_key=storage_meta.object_key,
        sha256=storage_meta.sha256,
        model_url=model_url,
        labels=labels[:150],
        warnings=warnings,
        skipped_features=skipped,
        provenance_summary={
            "buildings_source_verified_heights": buildings.source_verified_heights,
            "buildings_estimated_level_heights": buildings.estimated_level_heights,
            "buildings_estimated_fallback_heights": buildings.estimated_fallback_heights,
            "roads_source_verified_widths": roads.source_verified_widths,
            "roads_estimated_widths": roads.estimated_widths,
            "terrain_dem_derived": terrain.terrain_derived,
            "terrain_source": terrain.source_name,
            "visual_facades_and_trees": "approximate_visual (procedural)",
        },
    )

"""Scene assembly service organizing 3D meshes by category with automatic material-batch optimization."""

from collections import defaultdict
from typing import Optional
import trimesh


class SceneAssemblyStats:
    def __init__(self, mesh_count: int, total_vertices: int, total_faces: int) -> None:
        self.mesh_count = mesh_count
        self.total_vertices = total_vertices
        self.total_faces = total_faces


def _batch_by_material(
    named_meshes: list[tuple[str, trimesh.Trimesh]],
    prefix: str,
) -> list[tuple[str, trimesh.Trimesh]]:
    """Group meshes sharing the same PBR material into single batched meshes for fast GLB export & WebGL rendering."""
    groups: dict[str, list[trimesh.Trimesh]] = defaultdict(list)
    for name, mesh in named_meshes:
        if mesh is None or len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            continue
        mat = getattr(mesh.visual, "material", None)
        mat_name = getattr(mat, "name", None) or "default"
        # Preserve semantic prefix for Viewer3DShell layer toggles (building_, road_, path_, water_, park_)
        sub_prefix = name.split("_")[0] if "_" in name else prefix
        groups[f"{sub_prefix}_batch_{mat_name}"].append(mesh)

    batched: list[tuple[str, trimesh.Trimesh]] = []
    for batch_name, group in groups.items():
        if len(group) == 1:
            batched.append((batch_name, group[0]))
        else:
            combined = trimesh.util.concatenate(group)
            batched.append((batch_name, combined))
    return batched


def assemble_scene(
    *,
    terrain_mesh: trimesh.Trimesh,
    building_meshes: list[tuple[str, trimesh.Trimesh]],
    road_meshes: list[tuple[str, trimesh.Trimesh]],
    environment_meshes: list[tuple[str, trimesh.Trimesh]],
    scene_metadata: Optional[dict] = None,
    batch_threshold: int = 80,
) -> tuple[trimesh.Scene, SceneAssemblyStats]:
    """
    Combine generated meshes into a coherent, category-organized trimesh.Scene.
    When total mesh count exceeds `batch_threshold`, batches meshes by material while
    preserving semantic prefixes (`building_`, `road_`, `path_`, `water_`, `park_`, `terrain_`).
    """
    scene = trimesh.Scene()
    if scene_metadata:
        scene.metadata.update(scene_metadata)

    mesh_count = 0
    total_vertices = 0
    total_faces = 0

    def _add(name: str, mesh: trimesh.Trimesh) -> None:
        nonlocal mesh_count, total_vertices, total_faces
        if mesh is None or len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            return
        mesh.remove_unreferenced_vertices()
        scene.add_geometry(mesh, node_name=name, geom_name=name)
        mesh_count += 1
        total_vertices += int(len(mesh.vertices))
        total_faces += int(len(mesh.faces))

    _add("terrain_surface", terrain_mesh)

    total_items = len(building_meshes) + len(road_meshes) + len(environment_meshes)
    if total_items > batch_threshold:
        b_list = _batch_by_material(building_meshes, "building")
        r_list = _batch_by_material(road_meshes, "road")
        e_list = _batch_by_material(environment_meshes, "park")
    else:
        b_list = building_meshes
        r_list = road_meshes
        e_list = environment_meshes

    for name, mesh in b_list:
        _add(name, mesh)

    for name, mesh in r_list:
        _add(name, mesh)

    for name, mesh in e_list:
        _add(name, mesh)

    return scene, SceneAssemblyStats(
        mesh_count=mesh_count,
        total_vertices=total_vertices,
        total_faces=total_faces,
    )

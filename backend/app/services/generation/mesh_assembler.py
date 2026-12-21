"""Scene assembly service organizing 3D meshes by category and optimizing geometry."""

from typing import Optional
import trimesh


class SceneAssemblyStats:
    def __init__(self, mesh_count: int, total_vertices: int, total_faces: int) -> None:
        self.mesh_count = mesh_count
        self.total_vertices = total_vertices
        self.total_faces = total_faces


def assemble_scene(
    *,
    terrain_mesh: trimesh.Trimesh,
    building_meshes: list[tuple[str, trimesh.Trimesh]],
    road_meshes: list[tuple[str, trimesh.Trimesh]],
    environment_meshes: list[tuple[str, trimesh.Trimesh]],
    scene_metadata: Optional[dict] = None,
) -> tuple[trimesh.Scene, SceneAssemblyStats]:
    """Combine generated meshes into a coherent, category-organized trimesh.Scene."""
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

    for name, mesh in building_meshes:
        _add(name, mesh)

    for name, mesh in road_meshes:
        _add(name, mesh)

    for name, mesh in environment_meshes:
        _add(name, mesh)

    return scene, SceneAssemblyStats(
        mesh_count=mesh_count,
        total_vertices=total_vertices,
        total_faces=total_faces,
    )


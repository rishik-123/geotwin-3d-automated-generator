"""Open3D surface reconstruction (Poisson, Ball Pivoting, Alpha Shapes) and Trimesh conversion."""

from dataclasses import dataclass, field
import numpy as np
import open3d as o3d
import trimesh

from app.schemas.reconstruction import ReconstructionConfig, SurfaceMethod


class SurfaceReconstructionError(RuntimeError):
    """Raised when point cloud surface reconstruction fails to produce valid geometry."""


@dataclass
class ReconstructedSurface:
    mesh: trimesh.Trimesh
    scene: trimesh.Scene
    method: SurfaceMethod
    vertex_count: int
    face_count: int
    has_vertex_colors: bool
    warnings: list[str] = field(default_factory=list)


def _apply_elevation_palette(vertices: np.ndarray) -> np.ndarray:
    """Generate clean perceptual RGBA vertex colors by elevation when RGB is absent."""
    if len(vertices) == 0:
        return np.zeros((0, 4), dtype=np.uint8)
    z = vertices[:, 2]
    z_min = float(np.min(z))
    z_span = max(float(np.max(z) - z_min), 1e-6)
    t = np.clip((z - z_min) / z_span, 0.0, 1.0)
    # Earthy terrain -> warm sandstone -> slate blue-grey
    r = (95 + 115 * t).astype(np.uint8)
    g = (130 + 60 * (1.0 - np.abs(t - 0.5) * 2.0)).astype(np.uint8)
    b = (110 + 95 * (1.0 - t)).astype(np.uint8)
    a = np.full_like(r, 255)
    return np.column_stack((r, g, b, a))


def reconstruct_surface_from_point_cloud(
    pcd: o3d.geometry.PointCloud,
    config: ReconstructionConfig,
) -> ReconstructedSurface:
    """
    Reconstruct a 3D triangle mesh from an Open3D PointCloud using Poisson,
    Ball Pivoting, or Alpha Shapes, then convert to a Y-up glTF-compatible Trimesh Scene.
    """
    warnings: list[str] = []
    pts = np.asarray(pcd.points)
    if len(pts) < 10:
        raise SurfaceReconstructionError("Need at least 10 points for surface reconstruction.")

    work_pcd = o3d.geometry.PointCloud(pcd)
    bbox = work_pcd.get_axis_aligned_bounding_box()
    diag = float(np.linalg.norm(bbox.get_max_bound() - bbox.get_min_bound()))
    search_radius = max(0.25, diag * 0.05)

    work_pcd.estimate_normals(
        search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=search_radius, max_nn=30)
    )
    try:
        work_pcd.orient_normals_consistent_tangent_plane(k=min(15, max(3, len(pts) - 1)))
    except Exception:
        # Fallback: orient upward toward +Z
        work_pcd.orient_normals_to_align_with_direction(np.array([0.0, 0.0, 1.0]))

    method: SurfaceMethod = config.surface_method
    o3d_mesh: Optional_mesh = None  # type: ignore[name-defined]

    if method == "poisson":
        mesh_p, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
            work_pcd,
            depth=config.poisson_depth,
        )
        dens_arr = np.asarray(densities)
        if config.poisson_density_quantile > 0.0 and len(dens_arr) > 0:
            threshold = float(np.quantile(dens_arr, config.poisson_density_quantile))
            vertices_to_remove = dens_arr < threshold
            mesh_p.remove_vertices_by_mask(vertices_to_remove)
            warnings.append(
                f"Trimmed low-density Poisson vertices below quantile {config.poisson_density_quantile:.2f} "
                "to avoid hallucinating surfaces over sparse gaps."
            )
        o3d_mesh = mesh_p
    elif method == "ball_pivoting":
        nn_dists = np.asarray(work_pcd.compute_nearest_neighbor_distance())
        avg_dist = float(np.median(nn_dists)) if len(nn_dists) > 0 else max(0.1, diag * 0.01)
        radii = o3d.utility.DoubleVector([avg_dist * 1.5, avg_dist * 3.0, avg_dist * 6.0])
        o3d_mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_ball_pivoting(work_pcd, radii)
    elif method == "alpha_shape":
        nn_dists = np.asarray(work_pcd.compute_nearest_neighbor_distance())
        avg_dist = float(np.median(nn_dists)) if len(nn_dists) > 0 else max(0.2, diag * 0.02)
        alpha = max(0.1, avg_dist * 3.5)
        o3d_mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_alpha_shape(work_pcd, alpha)

    if o3d_mesh is None or len(o3d_mesh.triangles) == 0:
        raise SurfaceReconstructionError(
            f"Surface reconstruction ({method}) produced 0 triangles from {len(pts)} points."
        )

    o3d_mesh.remove_degenerate_triangles()
    o3d_mesh.remove_duplicated_triangles()
    o3d_mesh.remove_unreferenced_vertices()
    o3d_mesh.compute_vertex_normals()

    verts_zup = np.asarray(o3d_mesh.vertices)
    faces = np.asarray(o3d_mesh.triangles)

    if len(verts_zup) == 0 or len(faces) == 0:
        raise SurfaceReconstructionError("Cleaned reconstructed mesh has 0 valid faces.")

    has_rgb = o3d_mesh.has_vertex_colors()
    if has_rgb:
        vc_float = np.clip(np.asarray(o3d_mesh.vertex_colors) * 255.0, 0.0, 255.0).astype(np.uint8)
        alpha = np.full((len(vc_float), 1), 255, dtype=np.uint8)
        vertex_colors = np.hstack((vc_float, alpha))
    else:
        vertex_colors = _apply_elevation_palette(verts_zup)

    # Convert geospatial (X=East, Y=North, Z=Up) to glTF/Three.js (X=East, Y=Up, Z=-North)
    verts_yup = np.column_stack((verts_zup[:, 0], verts_zup[:, 2], -verts_zup[:, 1]))

    tri_mesh = trimesh.Trimesh(
        vertices=verts_yup,
        faces=faces,
        vertex_colors=vertex_colors,
        process=False,
    )

    scene = trimesh.Scene()
    scene.add_geometry(tri_mesh, node_name="reconstructed_surface", geom_name="reconstructed_surface_geom")

    return ReconstructedSurface(
        mesh=tri_mesh,
        scene=scene,
        method=method,
        vertex_count=int(len(tri_mesh.vertices)),
        face_count=int(len(tri_mesh.faces)),
        has_vertex_colors=has_rgb,
        warnings=warnings,
    )

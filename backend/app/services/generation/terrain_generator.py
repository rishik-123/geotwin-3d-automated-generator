"""Terrain mesh generator using DEM elevation grid or an explicitly labelled flat-ground fallback."""

from typing import Optional

import numpy as np
from PIL import Image
from pydantic import BaseModel
import trimesh

from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.material_service import MaterialService
from app.services.providers.elevation import TerrainMetadata


class TerrainGenerationResult(BaseModel):
    terrain_derived: bool
    source_name: str
    resolution_m: Optional[float] = None
    crs: str
    datum_offset_m: float = 0.0
    min_elevation_m: Optional[float] = None
    max_elevation_m: Optional[float] = None
    grid_resolution: int
    vertex_count: int
    face_count: int
    fallback_reason: Optional[str] = None


class TerrainSurface:
    """Provides both the triangulated terrain mesh and fast (x, z) ground elevation sampling."""

    def __init__(
        self,
        mesh: trimesh.Trimesh,
        metadata: TerrainGenerationResult,
        min_x: float,
        max_x: float,
        min_z: float,
        max_z: float,
        elev_grid_local: Optional[np.ndarray] = None,
    ) -> None:
        self.mesh = mesh
        self.metadata = metadata
        self._min_x = min_x
        self._max_x = max_x
        self._min_z = min_z
        self._max_z = max_z
        self._grid = elev_grid_local

    def sample_elevation_at(self, x: float, z: float) -> float:
        """Bilinearly sample local Y ground elevation at (x, z) in meters."""
        if self._grid is None:
            return 0.0
        rows, cols = self._grid.shape
        if rows < 2 or cols < 2:
            return 0.0

        u = np.clip((x - self._min_x) / max(self._max_x - self._min_x, 1e-6), 0.0, 1.0)
        v = np.clip((self._max_z - z) / max(self._max_z - self._min_z, 1e-6), 0.0, 1.0)

        col_f = u * (cols - 1)
        row_f = v * (rows - 1)
        c0 = int(np.floor(col_f))
        r0 = int(np.floor(row_f))
        c1 = min(c0 + 1, cols - 1)
        r1 = min(r0 + 1, rows - 1)
        dc = col_f - c0
        dr = row_f - r0

        e00 = self._grid[r0, c0]
        e01 = self._grid[r0, c1]
        e10 = self._grid[r1, c0]
        e11 = self._grid[r1, c1]

        return float(
            e00 * (1 - dc) * (1 - dr)
            + e01 * dc * (1 - dr)
            + e10 * (1 - dc) * dr
            + e11 * dc * dr
        )


def generate_terrain_surface(
    coord_service: CoordinateService,
    materials: MaterialService,
    terrain_meta: Optional[TerrainMetadata],
    grid_resolution: int = 24,
    satellite_image: Optional[Image.Image] = None,
) -> TerrainSurface:
    """Generate a triangulated terrain mesh aligned to the shared local coordinate frame."""
    frame = coord_service.frame
    min_x, max_x = frame.min_x_m, frame.max_x_m
    min_z, max_z = frame.min_z_m, frame.max_z_m

    has_dem = bool(
        terrain_meta is not None
        and terrain_meta.status == "available"
        and terrain_meta.grid_elevations is not None
        and len(terrain_meta.grid_elevations) >= 2
        and len(terrain_meta.grid_elevations[0]) >= 2
    )

    elev_grid_local: Optional[np.ndarray] = None
    datum_offset = 0.0
    if has_dem and terrain_meta is not None and terrain_meta.grid_elevations is not None:
        raw_grid = np.array(terrain_meta.grid_elevations, dtype=np.float64)
        datum_offset = float(np.min(raw_grid))
        elev_grid_local = raw_grid - datum_offset

    n = max(2, grid_resolution)
    xs = np.linspace(min_x, max_x, n)
    zs = np.linspace(max_z, min_z, n)

    vertices = np.zeros((n * n, 3), dtype=np.float64)
    for r in range(n):
        z_val = zs[r]
        for c in range(n):
            x_val = xs[c]
            y_val = 0.0
            if elev_grid_local is not None:
                rows_d, cols_d = elev_grid_local.shape
                u = c / (n - 1)
                v = r / (n - 1)
                cf = u * (cols_d - 1)
                rf = v * (rows_d - 1)
                c0, r0 = int(np.floor(cf)), int(np.floor(rf))
                c1, r1 = min(c0 + 1, cols_d - 1), min(r0 + 1, rows_d - 1)
                dc, dr = cf - c0, rf - r0
                y_val = (
                    elev_grid_local[r0, c0] * (1 - dc) * (1 - dr)
                    + elev_grid_local[r0, c1] * dc * (1 - dr)
                    + elev_grid_local[r1, c0] * (1 - dc) * dr
                    + elev_grid_local[r1, c1] * dc * dr
                )
            vertices[r * n + c] = [x_val, y_val, z_val]

    faces = []
    for r in range(n - 1):
        for c in range(n - 1):
            i0 = r * n + c
            i1 = i0 + 1
            i2 = (r + 1) * n + c
            i3 = i2 + 1
            faces.append([i0, i1, i3])
            faces.append([i0, i3, i2])

    mesh = trimesh.Trimesh(vertices=vertices, faces=np.array(faces, dtype=np.int64), process=True)
    if satellite_image is not None:
        sat_key = materials.register_satellite_material(satellite_image)
        span_x = max(max_x - min_x, 1e-6)
        span_z = max(max_z - min_z, 1e-6)
        uvs = np.column_stack(
            [
                np.clip((mesh.vertices[:, 0] - min_x) / span_x, 0.0, 1.0),
                np.clip((max_z - mesh.vertices[:, 2]) / span_z, 0.0, 1.0),
            ]
        )
        materials.apply_material(mesh, sat_key, uv=uvs)
    else:
        materials.apply_material(mesh, "terrain_dem" if has_dem else "terrain_fallback")

    meta = TerrainGenerationResult(
        terrain_derived=has_dem,
        source_name=terrain_meta.source_name if (has_dem and terrain_meta) else "Flat-Ground Fallback (No DEM)",
        resolution_m=terrain_meta.resolution_m if (has_dem and terrain_meta) else None,
        crs=frame.projected_crs,
        datum_offset_m=round(datum_offset, 2),
        min_elevation_m=terrain_meta.min_elevation_m if (has_dem and terrain_meta) else None,
        max_elevation_m=terrain_meta.max_elevation_m if (has_dem and terrain_meta) else None,
        grid_resolution=n,
        vertex_count=int(len(mesh.vertices)),
        face_count=int(len(mesh.faces)),
        fallback_reason=None if has_dem else (terrain_meta.detail if terrain_meta else "No terrain data provided"),
    )

    return TerrainSurface(
        mesh=mesh,
        metadata=meta,
        min_x=min_x,
        max_x=max_x,
        min_z=min_z,
        max_z=max_z,
        elev_grid_local=elev_grid_local,
    )

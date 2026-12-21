"""Reusable PBR material and procedural architectural facade texture system."""

import numpy as np
from PIL import Image, ImageDraw
import trimesh
from trimesh.visual.material import PBRMaterial


def _make_facade_image(
    wall_rgb: tuple[int, int, int],
    window_rgb: tuple[int, int, int],
    frame_rgb: tuple[int, int, int],
    ground_rgb: tuple[int, int, int],
    *,
    arched: bool = False,
) -> Image.Image:
    """Generate a 256x256 tileable 4-storey x 4-bay architectural facade texture."""
    size = 256
    img = Image.new("RGB", (size, size), wall_rgb)
    draw = ImageDraw.Draw(img)

    # Subtle horizontal floor ledges
    cols, rows = 4, 4
    cell_w = size // cols
    cell_h = size // rows

    # Ground floor band (bottom row in image = v near 0)
    draw.rectangle([0, size - cell_h, size, size], fill=ground_rgb)

    for r in range(rows):
        y0 = r * cell_h
        # Floor cornice line
        draw.line([(0, y0), (size, y0)], fill=frame_rgb, width=2)
        for c in range(cols):
            x0 = c * cell_w
            pad_x = 12
            pad_top = 10
            pad_bot = 10
            wx0, wy0 = x0 + pad_x, y0 + pad_top
            wx1, wy1 = x0 + cell_w - pad_x, y0 + cell_h - pad_bot

            # Window frame
            draw.rectangle([wx0 - 2, wy0 - 2, wx1 + 2, wy1 + 2], fill=frame_rgb)
            if arched:
                arch_h = (wx1 - wx0) // 2
                draw.pieslice([wx0, wy0, wx1, wy0 + arch_h * 2], start=180, end=360, fill=window_rgb)
                draw.rectangle([wx0, wy0 + arch_h, wx1, wy1], fill=window_rgb)
            else:
                draw.rectangle([wx0, wy0, wx1, wy1], fill=window_rgb)
                # Window mullion
                mid_x = (wx0 + wx1) // 2
                draw.line([(mid_x, wy0), (mid_x, wy1)], fill=frame_rgb, width=2)

    return img


class MaterialService:
    """Provides cached, reusable PBR materials (including procedural facade textures)."""

    def __init__(self) -> None:
        self._materials: dict[str, PBRMaterial] = {
            "facade_residential": PBRMaterial(
                name="facade_residential",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(234, 224, 206),
                    window_rgb=(36, 48, 62),
                    frame_rgb=(176, 165, 148),
                    ground_rgb=(205, 194, 176),
                ),
                metallicFactor=0.05,
                roughnessFactor=0.78,
            ),
            "facade_commercial": PBRMaterial(
                name="facade_commercial",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(218, 226, 234),
                    window_rgb=(32, 62, 88),
                    frame_rgb=(140, 154, 168),
                    ground_rgb=(180, 192, 204),
                ),
                metallicFactor=0.15,
                roughnessFactor=0.55,
            ),
            "facade_hospital": PBRMaterial(
                name="facade_hospital",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(242, 246, 250),
                    window_rgb=(42, 92, 118),
                    frame_rgb=(185, 200, 214),
                    ground_rgb=(218, 230, 240),
                ),
                metallicFactor=0.1,
                roughnessFactor=0.60,
            ),
            "facade_religious": PBRMaterial(
                name="facade_religious",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(245, 235, 212),
                    window_rgb=(40, 38, 34),
                    frame_rgb=(196, 176, 138),
                    ground_rgb=(225, 212, 184),
                    arched=True,
                ),
                metallicFactor=0.05,
                roughnessFactor=0.72,
            ),
            "facade_heritage": PBRMaterial(
                name="facade_heritage",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(232, 212, 180),
                    window_rgb=(44, 48, 52),
                    frame_rgb=(180, 158, 126),
                    ground_rgb=(208, 186, 152),
                    arched=True,
                ),
                metallicFactor=0.04,
                roughnessFactor=0.78,
            ),
            "building_roof": PBRMaterial(
                name="building_roof",
                baseColorFactor=[0.54, 0.52, 0.49, 1.0],
                metallicFactor=0.05,
                roughnessFactor=0.85,
            ),
            "rooftop_detail": PBRMaterial(
                name="rooftop_detail",
                baseColorFactor=[0.28, 0.34, 0.42, 1.0],
                metallicFactor=0.2,
                roughnessFactor=0.65,
            ),
            "religious_dome": PBRMaterial(
                name="religious_dome",
                baseColorFactor=[0.95, 0.93, 0.88, 1.0],
                metallicFactor=0.1,
                roughnessFactor=0.50,
            ),
            "road_main": PBRMaterial(
                name="road_main",
                baseColorFactor=[0.26, 0.29, 0.33, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.88,
            ),
            "road_residential": PBRMaterial(
                name="road_residential",
                baseColorFactor=[0.35, 0.38, 0.43, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.90,
            ),
            "pedestrian_path": PBRMaterial(
                name="pedestrian_path",
                baseColorFactor=[0.74, 0.65, 0.52, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.92,
            ),
            "terrain_dem": PBRMaterial(
                name="terrain_dem",
                baseColorFactor=[0.52, 0.46, 0.38, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.96,
            ),
            "terrain_fallback": PBRMaterial(
                name="terrain_fallback",
                baseColorFactor=[0.48, 0.43, 0.36, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.98,
            ),
            "water": PBRMaterial(
                name="water",
                baseColorFactor=[0.14, 0.48, 0.74, 1.0],
                metallicFactor=0.15,
                roughnessFactor=0.22,
            ),
            "park_open_space": PBRMaterial(
                name="park_open_space",
                baseColorFactor=[0.34, 0.58, 0.34, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.92,
            ),
            "tree_trunk": PBRMaterial(
                name="tree_trunk",
                baseColorFactor=[0.38, 0.26, 0.17, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.95,
            ),
            "tree_canopy": PBRMaterial(
                name="tree_canopy",
                baseColorFactor=[0.24, 0.48, 0.22, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.88,
            ),
        }

    def get(self, key: str) -> PBRMaterial:
        return self._materials[key]

    def apply_material(
        self,
        mesh: trimesh.Trimesh,
        material_key: str,
        uv: np.ndarray | None = None,
    ) -> trimesh.Trimesh:
        """Assign a shared PBR material (with optional UV coordinates for textured facades)."""
        mat = self.get(material_key)
        if uv is not None:
            mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=mat)
        else:
            mesh.visual = trimesh.visual.TextureVisuals(material=mat)
        return mesh

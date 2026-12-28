"""Reusable PBR material and colourful procedural architectural facade texture system."""

from typing import Optional

import numpy as np
from PIL import Image, ImageColor, ImageDraw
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

    cols, rows = 4, 4
    cell_w = size // cols
    cell_h = size // rows

    # Ground floor band (bottom row in image = v near 0)
    draw.rectangle([0, size - cell_h, size, size], fill=ground_rgb)

    for r in range(rows):
        y0 = r * cell_h
        draw.line([(0, y0), (size, y0)], fill=frame_rgb, width=3)
        for c in range(cols):
            x0 = c * cell_w
            pad_x = 12
            pad_top = 10
            pad_bot = 10
            wx0, wy0 = x0 + pad_x, y0 + pad_top
            wx1, wy1 = x0 + cell_w - pad_x, y0 + cell_h - pad_bot

            draw.rectangle([wx0 - 2, wy0 - 2, wx1 + 2, wy1 + 2], fill=frame_rgb)
            if arched:
                arch_h = (wx1 - wx0) // 2
                draw.pieslice([wx0, wy0, wx1, wy0 + arch_h * 2], start=180, end=360, fill=window_rgb)
                draw.rectangle([wx0, wy0 + arch_h, wx1, wy1], fill=window_rgb)
            else:
                draw.rectangle([wx0, wy0, wx1, wy1], fill=window_rgb)
                mid_x = (wx0 + wx1) // 2
                draw.line([(mid_x, wy0), (mid_x, wy1)], fill=frame_rgb, width=2)

    return img


class MaterialService:
    """Provides cached, reusable PBR materials (including vibrant procedural facade textures)."""

    def __init__(self) -> None:
        self._materials: dict[str, PBRMaterial] = {
            "facade_residential_1": PBRMaterial(
                name="facade_residential_1",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(228, 174, 142),
                    window_rgb=(32, 52, 68),
                    frame_rgb=(178, 126, 98),
                    ground_rgb=(194, 134, 102),
                ),
                metallicFactor=0.05,
                roughnessFactor=0.76,
            ),
            "facade_residential_2": PBRMaterial(
                name="facade_residential_2",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(236, 204, 142),
                    window_rgb=(34, 48, 72),
                    frame_rgb=(186, 154, 98),
                    ground_rgb=(204, 168, 108),
                ),
                metallicFactor=0.05,
                roughnessFactor=0.76,
            ),
            "facade_residential_3": PBRMaterial(
                name="facade_residential_3",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(182, 212, 182),
                    window_rgb=(34, 54, 48),
                    frame_rgb=(132, 164, 134),
                    ground_rgb=(146, 178, 148),
                ),
                metallicFactor=0.05,
                roughnessFactor=0.78,
            ),
            "facade_residential_4": PBRMaterial(
                name="facade_residential_4",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(178, 204, 228),
                    window_rgb=(26, 54, 86),
                    frame_rgb=(128, 156, 184),
                    ground_rgb=(142, 170, 198),
                ),
                metallicFactor=0.06,
                roughnessFactor=0.74,
            ),
            "facade_commercial": PBRMaterial(
                name="facade_commercial",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(148, 190, 222),
                    window_rgb=(24, 72, 114),
                    frame_rgb=(104, 142, 176),
                    ground_rgb=(116, 154, 186),
                ),
                metallicFactor=0.18,
                roughnessFactor=0.50,
            ),
            "facade_hospital": PBRMaterial(
                name="facade_hospital",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(234, 246, 250),
                    window_rgb=(26, 108, 136),
                    frame_rgb=(162, 198, 212),
                    ground_rgb=(208, 76, 76),
                ),
                metallicFactor=0.1,
                roughnessFactor=0.58,
            ),
            "facade_religious": PBRMaterial(
                name="facade_religious",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(246, 228, 180),
                    window_rgb=(54, 40, 24),
                    frame_rgb=(198, 166, 98),
                    ground_rgb=(224, 198, 136),
                    arched=True,
                ),
                metallicFactor=0.08,
                roughnessFactor=0.68,
            ),
            "facade_heritage": PBRMaterial(
                name="facade_heritage",
                baseColorTexture=_make_facade_image(
                    wall_rgb=(222, 174, 116),
                    window_rgb=(58, 38, 26),
                    frame_rgb=(172, 128, 78),
                    ground_rgb=(192, 142, 88),
                    arched=True,
                ),
                metallicFactor=0.05,
                roughnessFactor=0.76,
            ),
            "building_roof_slate": PBRMaterial(
                name="building_roof_slate",
                baseColorFactor=[0.38, 0.42, 0.48, 1.0],
                metallicFactor=0.08,
                roughnessFactor=0.84,
            ),
            "building_roof_terracotta": PBRMaterial(
                name="building_roof_terracotta",
                baseColorFactor=[0.68, 0.36, 0.28, 1.0],
                metallicFactor=0.04,
                roughnessFactor=0.84,
            ),
            "building_roof_warm": PBRMaterial(
                name="building_roof_warm",
                baseColorFactor=[0.58, 0.52, 0.44, 1.0],
                metallicFactor=0.04,
                roughnessFactor=0.86,
            ),
            "rooftop_detail": PBRMaterial(
                name="rooftop_detail",
                baseColorFactor=[0.20, 0.42, 0.64, 1.0],
                metallicFactor=0.2,
                roughnessFactor=0.62,
            ),
            "religious_dome": PBRMaterial(
                name="religious_dome",
                baseColorFactor=[0.92, 0.76, 0.32, 1.0],
                metallicFactor=0.25,
                roughnessFactor=0.42,
            ),
            "road_main": PBRMaterial(
                name="road_main",
                baseColorFactor=[0.18, 0.21, 0.26, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.88,
            ),
            "road_residential": PBRMaterial(
                name="road_residential",
                baseColorFactor=[0.28, 0.32, 0.38, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.90,
            ),
            "pedestrian_path": PBRMaterial(
                name="pedestrian_path",
                baseColorFactor=[0.78, 0.56, 0.38, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.92,
            ),
            "terrain_dem": PBRMaterial(
                name="terrain_dem",
                baseColorFactor=[0.56, 0.52, 0.38, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.96,
            ),
            "terrain_fallback": PBRMaterial(
                name="terrain_fallback",
                baseColorFactor=[0.52, 0.48, 0.36, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.98,
            ),
            "water": PBRMaterial(
                name="water",
                baseColorFactor=[0.10, 0.56, 0.84, 1.0],
                metallicFactor=0.15,
                roughnessFactor=0.22,
            ),
            "park_open_space": PBRMaterial(
                name="park_open_space",
                baseColorFactor=[0.22, 0.62, 0.28, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.92,
            ),
            "tree_trunk": PBRMaterial(
                name="tree_trunk",
                baseColorFactor=[0.42, 0.26, 0.14, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.95,
            ),
            "tree_canopy": PBRMaterial(
                name="tree_canopy",
                baseColorFactor=[0.16, 0.54, 0.22, 1.0],
                metallicFactor=0.0,
                roughnessFactor=0.88,
            ),
        }

    def get(self, key: str) -> PBRMaterial:
        return self._materials[key]

    def register_satellite_material(self, image: Image.Image) -> str:
        """Register an AOI satellite orthophoto texture material for terrain and flat rooftops."""
        key = "terrain_satellite"
        self._materials[key] = PBRMaterial(
            name=key,
            baseColorTexture=image,
            metallicFactor=0.0,
            roughnessFactor=0.95,
        )
        return key

    @staticmethod
    def _parse_color_rgb(raw_color: Optional[str]) -> Optional[tuple[int, int, int]]:
        if not raw_color or not isinstance(raw_color, str):
            return None
        cleaned = raw_color.strip().lower()
        if not cleaned:
            return None
        try:
            rgb = ImageColor.getrgb(cleaned)
            return (int(rgb[0]), int(rgb[1]), int(rgb[2]))
        except ValueError:
            return None

    def get_facade_material_key(self, base_key: str, facade_color: Optional[str]) -> str:
        """Return a cached facade material key tinted to Overture/OSM facade_color when valid."""
        rgb = self._parse_color_rgb(facade_color)
        if rgb is None:
            return base_key
        cache_key = f"{base_key}_rgb_{rgb[0]}_{rgb[1]}_{rgb[2]}"
        if cache_key not in self._materials:
            frame_rgb = (max(0, rgb[0] - 48), max(0, rgb[1] - 48), max(0, rgb[2] - 48))
            ground_rgb = (max(0, rgb[0] - 28), max(0, rgb[1] - 28), max(0, rgb[2] - 28))
            arched = base_key in ("facade_religious", "facade_heritage")
            self._materials[cache_key] = PBRMaterial(
                name=cache_key,
                baseColorTexture=_make_facade_image(
                    wall_rgb=rgb,
                    window_rgb=(28, 46, 66),
                    frame_rgb=frame_rgb,
                    ground_rgb=ground_rgb,
                    arched=arched,
                ),
                metallicFactor=0.08,
                roughnessFactor=0.72,
            )
        return cache_key

    def get_roof_material_key(self, base_key: str, roof_color: Optional[str]) -> str:
        """Return a cached roof material key tinted to Overture/OSM roof_color when valid."""
        rgb = self._parse_color_rgb(roof_color)
        if rgb is None:
            return base_key
        cache_key = f"roof_rgb_{rgb[0]}_{rgb[1]}_{rgb[2]}"
        if cache_key not in self._materials:
            self._materials[cache_key] = PBRMaterial(
                name=cache_key,
                baseColorFactor=[round(rgb[0] / 255.0, 3), round(rgb[1] / 255.0, 3), round(rgb[2] / 255.0, 3), 1.0],
                metallicFactor=0.06,
                roughnessFactor=0.84,
            )
        return cache_key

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

"""Tests for Esri satellite orthophoto fetching, terrain/rooftop draping, and Overture color materials."""

from io import BytesIO

import httpx
import numpy as np
from PIL import Image

from app.core.config import Settings
from app.services.generation.building_generator import generate_buildings
from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.material_service import MaterialService
from app.services.generation.terrain_generator import generate_terrain_surface
from app.services.providers.imagery import fetch_satellite_imagery


def _png_tile_bytes(rgb: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (256, 256), rgb)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_fetch_satellite_imagery_stitches_and_crops() -> None:
    tile_bytes = _png_tile_bytes((40, 110, 65))

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=tile_bytes)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    settings = Settings(satellite_imagery_enabled=True, satellite_max_tiles=16, satellite_texture_max_px=512)
    res = fetch_satellite_imagery([72.8315, 18.9305, 72.8345, 18.9335], settings, http_client=client)

    assert res.status == "available"
    assert res.tiles_fetched >= 1
    assert res.image is not None
    assert max(res.image.width, res.image.height) <= 512


def test_fetch_satellite_imagery_graceful_fallback_on_error() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    settings = Settings(satellite_imagery_enabled=True)
    res = fetch_satellite_imagery([72.8315, 18.9305, 72.8345, 18.9335], settings, http_client=client)

    assert res.status == "unavailable"
    assert res.image is None


def test_terrain_and_building_satellite_draping_and_overture_colors() -> None:
    bbox = [72.8325, 18.9305, 72.8350, 18.9330]
    coord = CoordinateService(bbox, projected_crs="EPSG:32643")
    mats = MaterialService()
    sat_img = Image.new("RGB", (256, 256), (90, 120, 80))

    terrain = generate_terrain_surface(coord, mats, None, grid_resolution=6, satellite_image=sat_img)
    assert terrain.mesh.visual.material.name == "terrain_satellite"
    assert terrain.mesh.visual.uv is not None
    assert float(np.min(terrain.mesh.visual.uv)) >= 0.0
    assert float(np.max(terrain.mesh.visual.uv)) <= 1.0

    features = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[72.8330, 18.9310], [72.8334, 18.9310], [72.8334, 18.9314], [72.8330, 18.9314], [72.8330, 18.9310]]],
            },
            "properties": {
                "osm_id": "overture/color-test",
                "height_m": 15.0,
                "height_source": "source_verified",
                "facade_color": "#d9c7a8",
                "roof_shape": "flat",
            },
        },
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[72.8340, 18.9320], [72.8343, 18.9320], [72.8343, 18.9323], [72.8340, 18.9323], [72.8340, 18.9320]]],
            },
            "properties": {
                "osm_id": "overture/roof-color-test",
                "height_m": 10.0,
                "height_source": "source_verified",
                "roof_color": "#883322",
                "roof_shape": "flat",
            },
        },
    ]

    meshes, res = generate_buildings(features, coord, terrain, mats, use_satellite_roofs=True)
    assert res.buildings_generated == 2
    mesh_map = dict(meshes)
    assert mesh_map["building_overture_color-test_walls"].visual.material.name.endswith("_rgb_217_199_168")
    assert mesh_map["building_overture_color-test_roof"].visual.material.name == "terrain_satellite"
    assert mesh_map["building_overture_roof-color-test_roof"].visual.material.name == "roof_rgb_136_51_34"

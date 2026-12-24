"""Edge-case unit tests for 3D generation coordinate alignment and materials."""

from __future__ import annotations

import pytest

from app.services.generation.coordinate_service import CoordinateService
from app.services.generation.material_service import _make_facade_image


def test_coordinate_service_rejects_malformed_bbox_length() -> None:
    with pytest.raises(ValueError, match="aoi_bbox must contain"):
        CoordinateService([72.83, 18.93, 72.84])


def test_coordinate_service_rejects_inverted_bbox() -> None:
    with pytest.raises(ValueError, match="Invalid EPSG:4326"):
        CoordinateService([72.84, 18.93, 72.83, 18.94])


def test_coordinate_service_center_maps_near_origin() -> None:
    svc = CoordinateService([72.83, 18.93, 72.84, 18.94])
    x, z = svc.lonlat_to_local_xz(72.835, 18.935)
    assert abs(x) < 1e-3
    assert abs(z) < 1e-3


def test_coordinate_service_frame_dimensions_positive() -> None:
    svc = CoordinateService([72.83, 18.93, 72.84, 18.94])
    assert svc.frame.width_m > 0
    assert svc.frame.depth_m > 0
    assert svc.frame.projected_crs.startswith("EPSG:326")


def test_make_facade_image_returns_256_rgb_image() -> None:
    img = _make_facade_image((220, 210, 195), (40, 60, 80), (90, 90, 90), (180, 170, 160))
    assert img.size == (256, 256)
    assert img.mode == "RGB"


def test_make_facade_image_arched_variant() -> None:
    img = _make_facade_image((240, 235, 220), (30, 50, 70), (100, 95, 85), (200, 195, 185), arched=True)
    assert img.size == (256, 256)
    assert img.mode == "RGB"


def test_coordinate_service_southern_hemisphere_utm() -> None:
    svc = CoordinateService([151.20, -33.87, 151.21, -33.86])
    assert svc.frame.projected_crs.startswith("EPSG:327")


def test_coordinate_service_rejects_out_of_range_latitude() -> None:
    with pytest.raises(ValueError, match="Invalid EPSG:4326"):
        CoordinateService([72.83, -95.0, 72.84, 18.94])

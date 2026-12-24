"""Edge-case unit tests for 3D generation coordinate alignment and materials."""

from __future__ import annotations

import pytest

from app.services.generation.coordinate_service import CoordinateService


def test_coordinate_service_rejects_malformed_bbox_length() -> None:
    with pytest.raises(ValueError, match="4"):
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

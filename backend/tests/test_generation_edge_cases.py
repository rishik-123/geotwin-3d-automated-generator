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
